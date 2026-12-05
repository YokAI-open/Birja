"""Verify the launch handoff in disposable PostgreSQL with synthetic quotes."""

import asyncio
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.corporate_action import StockActionEvent, StockActionState
from app.models.stock import StockDataAdmission, StockInstrument, StockQuote, StockSession
from app.models.stock_catalog import StockCatalogAdmission
from app.models.stock_catalog_finance import StockCatalogFinancialQuote, StockCatalogStatus
from app.services import corporate_actions as actions
from app.services import stock_catalog_trading, stock_sessions, stock_trading
from app.services.alpaca_actions import ActionBatch, ActionCoverage, ActionObservation
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.dividends import DividendRefused
from app.services.portfolios import OwnedActivePortfolio
from app.services.stock_action_reconciliation import reconcile
from app.services.stock_catalog_actions import load_catalog_action_authority
from app.services.stock_ownership import StockMovementInput, append_stock_movement
from app.services.stock_quotes import load_stock_catalog
from app.services.stock_status import persist_status_batch
from app.services.stock_status_rules import StatusBatch, StatusEvent
from app.tasks.dividends import run_dividend_cycle
from app.tasks.stock_actions import (
    _catalog_cohort_key,
    _catalog_proof_key,
    _featured_proof_key,
    run_stock_action_cycle,
)
from tests.dividend_fixtures import scheduler
from tests.portfolio_fixtures import economic_snapshot, portfolio_session
from tests.stock_action_fixtures import synthetic_fill, synthetic_opening
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_portfolio_stock_trading import order
from tests.test_stock_action_monitoring import catalog_monitor as catalog_monitor
from tests.test_stock_action_monitoring import dividend_wire_facts
from tests.test_stock_action_monitoring import finance_0025 as finance_0025
from tests.test_stock_action_monitoring import finance_0026 as finance_0026
from tests.test_stock_admission import action_admitted, admitted
from tests.test_stock_catalog_financial_actions import (
    _authority,
    _catalog_review,
    _dividend,
    _featured_dividend_review,
    _held_history_request,
    _post,
    _renew_catalog_review,
    _scheduler,
)
from tests.test_stock_catalog_financial_actions import scoped_actions as scoped_actions
from tests.test_stock_catalog_sql_actions import action_case as action_case
from tests.test_stock_catalog_sql_actions import cash
from tests.test_stock_catalog_trading import _confirmation

_DURABLE_SCOPE = {
    "durable_accounting": True,
    "backup_restore": True,
    "retention_mode": "durable-accounting",
}


async def _books(factory):
    async with factory() as db:
        result = await economic_snapshot(await db.connection())
    result.pop("stock_dividend_entitlements", None)
    return result


def _session(monkeypatch, cutoff):
    """Supply one test exchange session through the calendar adapter."""
    calendar_bounds = stock_sessions._calendar_bounds

    def bounds(exchange, start, end):
        baseline = calendar_bounds(exchange, start, end)
        if not start <= cutoff.date() <= end:
            return baseline
        rows = [row for row in baseline if row[0] != cutoff.date()]
        rows.append((cutoff.date(), cutoff, cutoff + timedelta(hours=4)))
        return tuple(sorted(rows))

    monkeypatch.setattr(stock_sessions, "_calendar_bounds", bounds)


async def _open_book(factory, coin_id, owner, origin):
    async with factory.begin() as db:
        state = await db.get(StockActionState, coin_id)
        if state is None:
            state = StockActionState(coin_id=coin_id, admission_generation=4)
            db.add(state)
        state.journal_start_at = state.complete_from = origin
        state.sequence = 1
        await db.flush()
        await synthetic_opening(db, coin_id, owner, origin)


async def _move_book(factory, coin_id, owner, when, side):
    async with factory.begin() as db:
        fill = await synthetic_fill(db, coin_id, owner, side=side, created_at=when)
        await append_stock_movement(
            db,
            StockMovementInput(
                owner,
                coin_id,
                Decimal(-2 if side == "sell" else 2),
                Decimal(0 if side == "sell" else 20),
                "fill:" + str(fill.id),
                trade_id=fill.id,
                portfolio_id=fill.portfolio_id,
            ),
        )


@pytest.mark.parametrize("historical", [True, False], ids=["payable", "forecast"])
async def test_launch_eligibility_both_source_paths(
    catalog_monitor, redis_client, engine, monkeypatch, historical
):
    _, settings, origin, binding, admission_id = catalog_monitor
    await asyncio.to_thread(run_test_migration, "head")
    await install_current_test_grants()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=20) if historical else now + timedelta(hours=1)
    _session(monkeypatch, cutoff)
    day = cutoff.date()
    facts = {key: day.isoformat() for key in ("ex_date", "record_date", "payable_date")}
    async with factory.begin() as db:
        instruments = (await db.scalars(select(StockInstrument))).all()
        for instrument in instruments:
            if instrument.coin_id != binding.coin_id:
                instrument.provider_asset_id = f"synthetic-{instrument.coin_id}"
                instrument.provider_verified_at = origin
        featured = await db.scalar(
            text("SELECT id FROM coins WHERE symbol='AAPL' AND asset_class='stock'")
        )
        featured_wire, featured_review = dividend_wire_facts(
            origin, now, "AAPL", f"synthetic-{featured}", "NASDAQ"
        )
        catalog_wire, catalog_review = dividend_wire_facts(
            origin,
            now,
            "FQA",
            binding.provider_asset_id,
            "NASDAQ",
            catalog=(binding.catalog_id, binding.listing_id),
        )
        grant = await db.get(StockCatalogAdmission, admission_id)
        grant.scope = {**grant.scope, "dividend_evidence": [catalog_review | facts]}
        template = action_admitted()
        featured_admission = replace(
            template,
            scope={**template.scope, "dividend_evidence": [featured_review | facts]},
            allowed_fields=sorted(set(template.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS),
        )
        for current in (featured_admission, admitted("reference")):
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            current,
                            reviewed_at=origin,
                            valid_from=origin,
                            valid_until=now + timedelta(hours=2),
                            quota={**current.quota, "requests_per_minute": 200},
                        )
                    )
                )
            )
        owner = await db.scalar(
            text("INSERT INTO users(email) VALUES ('launch-book@example.test') RETURNING id")
        )
        await db.execute(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
        late_owner = await db.scalar(
            text("INSERT INTO users(email) VALUES ('launch-late@example.test') RETURNING id")
        )
        await db.execute(text("SELECT initialize_portfolio(:owner)"), {"owner": late_owner})
    for coin in (featured, binding.coin_id):
        await _open_book(factory, coin, owner, origin)
    before = await _books(factory)
    rows = (featured_wire | facts, catalog_wire | facts)

    def respond(request):
        if request.url.host == "stream.data.alpaca.markets":
            return httpx.Response(200, content=b"", headers={"Content-Type": "text/event-stream"})
        params = request.url.params
        eligible = (
            [row for row in rows if row["id"] in params["ids"]]
            if "ids" in params
            else [
                row
                for row in rows
                if row["symbol"] in params["symbols"].split(",")
                and params["start"] <= row["process_date"] <= params["end"]
            ]
        )
        return httpx.Response(
            200, json={"corporate_actions": {"cash_dividends": eligible}, "next_page_token": None}
        )

    settings = settings.model_copy(update={"stock_dividend_launch_date": day})
    restarted = type(settings).model_validate(settings.model_dump())
    assert settings.stock_actions_segment_days == 100
    assert not settings.stock_dividend_posting_enabled
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as http:
        result = await run_stock_action_cycle(
            sessionmaker=factory, redis=redis_client, http=http, settings=settings, source_only=True
        )
    assert result.status == "ok"
    assert await _books(factory) == before
    async with scheduler(factory) as db:
        missing_date = await actions.dividend_launch_eligibility(db, -1, launch_date=None)
        missing_event = await actions.dividend_launch_eligibility(db, -1, launch_date=day)
        assert (missing_date.status, missing_date.reason) == ("held", "launch_date_required")
        assert (missing_event.status, missing_event.reason) == ("held", "unknown_event")
    if historical:
        await _move_book(factory, featured, owner, cutoff + timedelta(seconds=1), "sell")
        await _move_book(factory, featured, late_owner, cutoff, "buy")
        before = await _books(factory)
    for coin in (featured, binding.coin_id):
        async with scheduler(factory) as db:
            event = await db.scalar(
                select(StockActionEvent).where(StockActionEvent.coin_id == coin)
            )
            assert event is not None
            catalog = (
                await load_catalog_action_authority(
                    db, coin, datetime.now(UTC), account="birja", server="birja", allow_fixture=True
                )
                if coin == binding.coin_id
                else None
            )
            if historical:
                before_snapshot = await actions.dividend_launch_eligibility(
                    db, event.id, launch_date=day, catalog=catalog
                )
                assert (before_snapshot.status, before_snapshot.reason) == (
                    "held",
                    "historical_snapshot_unavailable",
                )
                retained = await actions.derive_dividend_entitlements(db, event.id, catalog=catalog)
                assert {row.user_id: row.eligible_quantity for row in retained} == (
                    {owner: Decimal(2), late_owner: Decimal(0)}
                    if catalog is None
                    else {owner: Decimal(2)}
                )
                positive = tuple(row for row in retained if row.eligible_quantity)
            before_launch = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=day + timedelta(days=1)
            )
            selected = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=restarted.stock_dividend_launch_date
            )
            after_launch = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=day - timedelta(days=1)
            )
            if historical:
                assert before_launch.status == "launch_excluded" and not before_launch.candidates
                assert selected.status == "verified" and selected.candidates == positive
                assert selected.proof is not None and selected.proof.observation_id > 0
                assert selected.proof.cutoff.cutoff == cutoff
                assert after_launch == selected
                expires = selected.proof.effective_expiry
                read_snapshots = actions._launch_snapshots

                async def expired_clock(_db, at=expires):
                    return at

                with monkeypatch.context() as proof_clock:

                    async def read_then_expire(db, proof, action, original=read_snapshots):
                        snapshots = await original(db, proof, action)
                        proof_clock.setattr(actions, "_clock", expired_clock)
                        return snapshots

                    proof_clock.setattr(actions, "_launch_snapshots", read_then_expire)
                    expired = await actions.dividend_launch_eligibility(
                        db, event.id, launch_date=day, catalog=catalog
                    )
                assert (expired.status, expired.reason) == ("held", "source_proof_changed")
                if catalog is None:
                    reconstruct = actions.reconstruct_stock_quantity
                    with monkeypatch.context() as derivation_clock:

                        async def reconstruct_then_expire(*args, original=reconstruct):
                            quantity = await original(*args)
                            derivation_clock.setattr(actions, "_clock", expired_clock)
                            return quantity

                        derivation_clock.setattr(
                            actions, "reconstruct_stock_quantity", reconstruct_then_expire
                        )
                        with pytest.raises(actions.ActionHeld, match="dividend_proof_changed"):
                            await actions.derive_dividend_entitlements(db, event.id)

                async def unconfirmed_units(*_args):
                    return 0, False

                with monkeypatch.context() as split_proof:
                    split_proof.setattr(actions, "_dividend_cutoff_units", unconfirmed_units)
                    no_split_proof = await actions.dividend_launch_eligibility(
                        db, event.id, launch_date=day, catalog=catalog
                    )
                assert (no_split_proof.status, no_split_proof.reason) == (
                    "held",
                    "historical_snapshot_unavailable",
                )
            else:
                assert selected.status == before_launch.status == after_launch.status == "forecast"
                assert not selected.candidates
    assert (await run_dividend_cycle(sessionmaker=factory, settings=settings)).accepted == 0
    assert await _books(factory) == before


async def _fixture_complete_window(conn, case, action, catalog, generation, sweep):
    """Recreate a completed window for the single-transaction operator fixture."""
    async with portfolio_session(conn) as db, db.begin():
        now = await db.scalar(text("SELECT clock_timestamp()"))
        calendar = await actions._load_admission(db, "calendar")
        if catalog is None:
            grants = {
                name: await actions._load_admission(db, name)
                for name in ("actions", "calendar", "reference")
            }
            policy = _featured_proof_key(
                grants,
                await load_stock_catalog(db),
                {"account": "birja", "server": "birja"},
                case.origin,
                31,
            )
        else:
            policy = _catalog_proof_key(catalog, 90, 31)
        cohort_policy = _catalog_cohort_key([(action.coin_id, policy)]) if catalog else policy
        state = await db.get(StockActionState, action.coin_id)
        state.health = "current"
        state.checked_at = now
        state.valid_until = case.lease
        state.next_blocking_at = None
        state.coverage_start = case.origin
        state.covered_until = now
        state.admission_generation = generation
        state.staged_continuation = {
            "state_epoch": state.epoch,
            "policy_key": cohort_policy,
            "completed_policy": policy,
            "last_completed": {
                "policy_key": cohort_policy,
                "start": case.origin.isoformat(),
                "end": now.isoformat(),
                "checked_at": now.isoformat(),
                "calendar_generation": calendar.generation,
                "known_sweep_key": sweep,
                "segment_days": 31,
                "replay": {
                    "start": case.origin.isoformat(),
                    "terminal_start": case.origin.isoformat(),
                    "end": now.isoformat(),
                    "target": now.isoformat(),
                    "reason": "historical_until_close",
                },
            },
        }
    if catalog is not None:
        await conn.execute(
            text("""
                UPDATE stock_catalog_action_coverage SET admission_id=:grant,
                  covered_until=:checked, observed_at=:checked, valid_until=:expires
                WHERE coin_id=:coin
            """),
            {"grant": generation, "checked": now, "expires": case.lease, "coin": action.coin_id},
        )


async def _prove_restricted_fill(conn, case, proof, catalog, settings):
    """Run the unchanged fill finalizer in a rollback-only transaction."""
    settings = settings.model_copy(update={"stock_data_enabled": True})
    cutoff = proof.cutoff.cutoff
    closes = cutoff + timedelta(hours=4)
    day = cutoff.date()
    root = OwnedActivePortfolio(case.world.first, case.world.owner)
    trial = await conn.begin_nested()
    try:
        async with portfolio_session(conn) as db, db.begin():
            now = await db.scalar(text("SELECT clock_timestamp()"))
            assert cutoff <= now
            calendar = await actions._load_admission(db, "calendar")
            await db.execute(delete(StockSession))
            sessions = stock_sessions.build_sessions(now, calendar)
            db.add_all([StockSession(**asdict(row)) for row in sessions])
            quote = {
                "coin_id": proof.coin_id,
                "source": "alpaca",
                "feed": "iex",
                "event_at": now,
                "collected_at": now,
                "session_date": day,
                "unit_epoch": proof.current_unit_epoch,
            }
            if catalog is None:
                for product in ("quotes", "status"):
                    template = admitted(product)
                    db.add(
                        StockDataAdmission(
                            **asdict(
                                replace(
                                    template,
                                    scope=template.scope | _DURABLE_SCOPE,
                                    reviewed_at=case.origin,
                                    valid_from=case.origin,
                                    valid_until=case.lease,
                                )
                            )
                        )
                    )
                db.add(StockQuote(**quote, bid=100, ask=102, mid=101, admission_generation=4))
                await db.flush()
                await persist_status_batch(
                    db,
                    StatusBatch(
                        events=(
                            StatusEvent(
                                proof.coin_id,
                                proof.provider_asset_id,
                                "normal",
                                now,
                                day,
                                1,
                                "synthetic-renewal-status",
                            ),
                        ),
                        observed_at=now,
                        admission_generation=4,
                        continuity_generation=1,
                        baseline_verified=True,
                        contiguous=True,
                        complete=True,
                        end_marker=True,
                    ),
                    coin_id=proof.coin_id,
                )
            else:
                binding = case.binding
                target = {"catalog_id": binding.catalog_id, "listing_id": binding.listing_id}
                halt = StockCatalogAdmission(
                    artifact="catalog_halt",
                    reference="Disposable renewal verification",
                    reviewed_at=case.origin,
                    valid_until=case.lease,
                    is_fixture=True,
                    fields={
                        field: ["collection", "execution", "storage", "backup"]
                        for field in ("report_digest", "event_at", "valid_until", "state")
                    },
                    scope={
                        "account": binding.account,
                        "server": binding.server,
                        "catalog_id": str(binding.catalog_id),
                        "listing_id": str(binding.listing_id),
                        "provider_asset_id": binding.provider_asset_id,
                        "feed": "nasdaq-rss",
                    },
                )
                db.add(halt)
                await db.flush()
                db.add(
                    StockCatalogStatus(
                        **target,
                        coin_id=binding.coin_id,
                        admission_id=halt.id,
                        state="normal",
                        report_digest="c" * 64,
                        event_at=now,
                        observed_at=now,
                        valid_until=now + timedelta(seconds=120),
                        session_date=day,
                    )
                )
                db.add(
                    StockCatalogFinancialQuote(
                        **target,
                        **quote,
                        provider_asset_id=binding.provider_asset_id,
                        provider_admission_id=binding.provider_admission_id,
                        execution_admission_id=binding.admission_id,
                        bid=Decimal("9.995"),
                        ask=Decimal("10.005"),
                        observed_at=now,
                        calendar_generation=proof.calendar_generation,
                        opens_at=cutoff,
                        closes_at=closes,
                        valid_until=now + timedelta(seconds=120),
                    )
                )
        await conn.execute(text("SET LOCAL ROLE birja_app"))
        async with portfolio_session(conn) as db:
            if catalog is None:
                fill, created = await stock_trading.execute(
                    db, portfolio=root, order=order(quantity="1"), settings=settings
                )
            else:
                loaded = await stock_catalog_trading.load_catalog_execution(
                    db,
                    settings,
                    binding.catalog_id,
                    binding.listing_id,
                    await db.scalar(text("SELECT clock_timestamp()")),
                    portfolio=root,
                )
                assert loaded.available, loaded.reason
                fill, created = await stock_catalog_trading.execute(
                    db,
                    portfolio=root,
                    catalog_id=binding.catalog_id,
                    order=_confirmation({"listing": binding.listing_id}),
                    settings=settings,
                )
            assert created and fill.held_after == 3
    finally:
        await trial.rollback()


@pytest.mark.parametrize("catalog_path", [False, True], ids=["featured", "catalog"])
async def test_renewed_resolved_dividend_keeps_exact_hold_fill_and_eligibility(
    scoped_actions, catalog_path, monkeypatch, settings
):
    conn, case = scoped_actions
    before_cash = await cash(conn, case.world.first)
    cutoff = datetime.now(UTC) + timedelta(seconds=8)
    _session(monkeypatch, cutoff)
    day = cutoff.date()
    case = replace(case, next_open=cutoff)
    await conn.execute(
        text("""
            INSERT INTO stock_sessions
              (exchange,session_date,opens_at,closes_at,calendar_admission_generation,
               coverage_start,coverage_end)
            SELECT 'NASDAQ',:day,:opens,:closes,generation,:day,:day
            FROM stock_data_admissions WHERE product='calendar'
            ON CONFLICT (exchange,session_date) DO UPDATE SET
              opens_at=excluded.opens_at, closes_at=excluded.closes_at
        """),
        {"day": day, "opens": cutoff, "closes": cutoff + timedelta(hours=4)},
    )
    action = _dividend(case, process_date=day, ex_date=day, record_date=day, payable_date=day)
    grant = None
    if catalog_path:
        action = await _catalog_review(conn, case, action, "a" * 64)
        generation = case.grant
    else:
        grant, action = await _featured_dividend_review(conn, case, action)
        generation = grant.generation
        template = admitted("reference")
        async with portfolio_session(conn) as db, db.begin():
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            template,
                            scope=template.scope | _DURABLE_SCOPE,
                            reviewed_at=case.origin,
                            valid_from=case.origin,
                            valid_until=case.lease,
                        )
                    )
                )
            )
            db.add(
                StockActionState(
                    coin_id=action.coin_id,
                    admission_generation=generation,
                    journal_start_at=case.origin,
                    complete_from=case.origin,
                    sequence=1,
                )
            )
            await db.flush()
            await synthetic_opening(
                db, action.coin_id, case.world.owner, case.origin, portfolio_id=case.world.first
            )
    uncertain = replace(
        action,
        rate=None,
        dividend_evidence_ref=None,
        dividend_evidence_digest=None,
        dividend_evidence_valid_until=None,
    )
    async with _scheduler(conn) as db, db.begin():
        catalog = await _authority(db, case) if catalog_path else None
        for item in (uncertain, action):
            (retained,) = await actions.persist_action_batch(
                db,
                ActionBatch(observations=(ActionObservation(item),), complete=True),
                grant,
                catalog=catalog,
            )
        assert await actions.persistent_action_holds(db, action.coin_id)

    request = await _held_history_request(conn, case, action, retained, catalog_path, generation)
    async with conn.begin_nested():
        await conn.execute(text("SET LOCAL ROLE birja_action_operator"))
        async with portfolio_session(conn) as db, db.begin():
            resolution_id = await reconcile(db, request, account="birja", server="birja")
        await conn.execute(text("RESET ROLE"))
    await asyncio.sleep(max(0, (cutoff - datetime.now(UTC)).total_seconds()) + 0.01)
    await _fixture_complete_window(conn, case, action, catalog, generation, "1" * 64)

    async with _scheduler(conn) as db, db.begin():
        (snapshot,) = await actions.derive_dividend_entitlements(
            db, retained.event_id, catalog=catalog
        )
        initial = await actions.dividend_launch_eligibility(
            db, retained.event_id, launch_date=day, catalog=catalog
        )
        assert initial.status == "verified" and initial.candidates == (snapshot,)
        assert initial.proof is not None and snapshot.eligible_quantity == 2
    if catalog_path:
        case, observed = await _renew_catalog_review(conn, case, action)
        generation = case.grant
    else:
        grant = replace(
            grant,
            generation=generation + 1,
            scope={
                **grant.scope,
                "dividend_evidence": [
                    grant.scope["dividend_evidence"][0] | {"evidence_digest": "b" * 64}
                ],
            },
        )
        generation = grant.generation
        await conn.execute(
            text("""
                UPDATE stock_data_admissions SET scope=CAST(:scope AS jsonb),generation=:generation
                WHERE product='actions'
            """),
            {"scope": json.dumps(grant.scope), "generation": generation},
        )
        observed = replace(action, observed_at=datetime.now(UTC), dividend_evidence_digest="b" * 64)

    sweep = "2" * 64
    async with _scheduler(conn) as db, db.begin():
        catalog = await _authority(db, case) if catalog_path else None
        (reviewed,) = await actions.persist_action_batch(
            db,
            ActionBatch(
                observations=(ActionObservation(observed),),
                coverage=(
                    ActionCoverage(
                        "known_id",
                        action.provider_event_id,
                        action.provider_event_id,
                        True,
                        "matched",
                    ),
                ),
                complete=True,
            ),
            grant,
            catalog=catalog,
            known_sweep_key=sweep,
        )
        assert reviewed == retained
    await _fixture_complete_window(conn, case, observed, catalog, generation, sweep)
    async with _scheduler(conn) as db, db.begin():
        assert not await actions.persistent_action_holds(db, action.coin_id)
        expired_launch = await actions.dividend_launch_eligibility(
            db, retained.event_id, launch_date=day + timedelta(days=1), catalog=catalog
        )
        assert expired_launch.status == "launch_excluded"
        renewed = await actions.dividend_launch_eligibility(
            db, retained.event_id, launch_date=day, catalog=catalog
        )
        assert renewed.status == "verified" and renewed.candidates == (snapshot,)
        assert renewed.proof is not None
        assert renewed.proof.observation_id != initial.proof.observation_id
        assert renewed.proof.admission_generation == generation
        assert renewed.proof.known_sweep_key == sweep

    assert (
        await conn.scalar(
            text("SELECT id FROM stock_action_resolutions WHERE event_id=:event"),
            {"event": retained.event_id},
        )
        == resolution_id
    )
    with pytest.raises(DividendRefused):
        await _post(
            conn,
            {
                "portfolio_id": snapshot.portfolio_id,
                "event_id": retained.event_id,
                "entitlement_id": snapshot.id,
                "expected_revision_fingerprint": renewed.proof.revision_fingerprint,
                "expected_entitlement_fingerprint": snapshot.fingerprint,
            },
        )
    assert await cash(conn, case.world.first) == before_cash
    assert await conn.scalar(text("SELECT count(*) FROM stock_dividend_payments")) == 0
    await _prove_restricted_fill(conn, case, renewed.proof, catalog, settings)
    assert await cash(conn, case.world.first) == before_cash

    async with portfolio_session(conn) as db, db.begin():
        state = await db.get(StockActionState, action.coin_id)
        current_stage = state.staged_continuation
    marker = current_stage["last_completed"]
    replay = marker["replay"] | {"terminal_start": (case.origin - timedelta(seconds=1)).isoformat()}
    checks = [
        ({"admission_generation": generation + 1}, "held"),
        ({"coverage_start": cutoff + timedelta(microseconds=1)}, "held"),
        ({"staged_continuation": {}}, "held"),
        (
            {
                "staged_continuation": current_stage
                | {
                    "last_completed": marker
                    | {"calendar_generation": marker["calendar_generation"] + 1}
                }
            },
            "held",
        ),
        (
            {
                "staged_continuation": current_stage
                | {"last_completed": marker | {"replay": replay}}
            },
            "held",
        ),
    ]
    if catalog is not None:
        checks.append(
            ({"staged_continuation": current_stage | {"completed_policy": "f" * 64}}, "held")
        )
        earlier = (case.origin - timedelta(seconds=1)).isoformat()
        replay = marker["replay"] | {"start": earlier, "terminal_start": earlier}
        cohort_policy = _catalog_cohort_key(
            [(action.coin_id, current_stage["completed_policy"]), (action.coin_id + 1, "f" * 64)]
        )
        checks.append(
            (
                {
                    "staged_continuation": current_stage
                    | {
                        "policy_key": cohort_policy,
                        "last_completed": marker | {"replay": replay, "policy_key": cohort_policy},
                    }
                },
                "verified",
            )
        )
    for changed, expected_status in checks:
        scenario = await conn.begin_nested()
        try:
            async with portfolio_session(conn) as db, db.begin():
                state = await db.get(StockActionState, action.coin_id)
                for field, value in changed.items():
                    setattr(state, field, value)
            async with _scheduler(conn) as db, db.begin():
                current = await actions.dividend_launch_eligibility(
                    db, retained.event_id, launch_date=day, catalog=catalog
                )
                assert current.status == expected_status
                assert current.candidates == ((snapshot,) if expected_status == "verified" else ())
        finally:
            await scenario.rollback()

    if catalog is not None:
        mismatched = replace(
            catalog, binding=replace(catalog.binding, provider_asset_id="different-issue")
        )
        async with _scheduler(conn) as db, db.begin():
            refused = await actions.dividend_launch_eligibility(
                db, retained.event_id, launch_date=day, catalog=mismatched
            )
            assert refused.status == "held" and not refused.candidates

    async with _scheduler(conn) as db, db.begin():
        await actions.persist_action_batch(
            db,
            ActionBatch(
                coverage=(
                    ActionCoverage(
                        "known_id",
                        action.provider_event_id,
                        action.provider_event_id,
                        False,
                        "missing_or_uncertain",
                    ),
                ),
                complete=True,
            ),
            grant,
            catalog=catalog,
        )
        assert await actions.persistent_action_holds(db, action.coin_id)
        refused = await actions.dividend_launch_eligibility(
            db, retained.event_id, launch_date=day, catalog=catalog
        )
        assert refused.status == "held" and not refused.candidates
