"""Real PostgreSQL continuity; private provider traffic is always mocked."""

import asyncio
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import SchedulerSettings
from app.db.portfolio_bootstrap import GRANTS_0026_SQL
from app.models.corporate_action import (
    StockActionEvent,
    StockActionObservation,
    StockActionRevision,
    StockActionSource,
    StockActionState,
    StockDividendEntitlement,
    StockOwnershipMovement,
)
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog import StockCatalogAdmission, StockCatalogListing
from app.models.stock_catalog_finance import StockCatalogActionCoverage, StockCatalogInstrument
from app.models.trade import Holding
from app.services.alpaca_actions import (
    ActionBatch,
    ActionBudget,
    _ulid_millis,
    fetch_action_snapshot,
    recheck_action_ids,
    replay_action_mutations,
)
from app.services.corporate_action_rules import classify_action
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.stock_catalog_action_demand import _key, record_catalog_action_interest
from app.services.stock_catalog_actions import (
    catalog_action_candidates,
    load_catalog_action_authority,
)
from app.services.stock_catalog_promotion import CATALOG_ACTION_FIELDS
from app.services.stock_ownership import acquire_stock_gate
from app.services.stock_quote_rules import StockMapping
from app.services.stock_sessions import build_sessions
from app.tasks import stock_actions, stock_catalog_import
from tests.test_alpaca_actions import CURSOR, LAST
from tests.test_alpaca_actions import frame as replay_frame
from tests.test_dividend_source_evidence import REVIEWED_DIVIDEND
from tests.test_stock_admission import action_admitted, admitted
from tests.test_stock_catalog_promotion import (
    ACCOUNT,
    FIRST_ASSET,
    OTHER_ASSET,
    SERVER,
    _listing,
    _promote,
    _reviewed_grant,
)
from tests.test_stock_catalog_promotion import finance_0025 as finance_0025
from tests.test_stock_catalog_promotion import finance_0026 as finance_0026
from tests.test_stock_catalog_publish import _manifest, _publish, _rights, _sha
from tests.test_stock_sessions import evidence

pytestmark = pytest.mark.usefixtures("clean_account_attempts")


@pytest_asyncio.fixture
async def monitor(engine, clean_stock_discovery, redis_client):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    baseline = now - timedelta(days=2)
    async with factory.begin() as db:
        rows = (await db.execute(select(StockInstrument))).scalars().all()
        saved = [(r.coin_id, r.provider_asset_id, r.provider_verified_at) for r in rows]
        for row in rows:
            row.provider_asset_id = f"synthetic-{row.coin_id}"
            row.provider_verified_at = baseline - timedelta(days=1)
        for auth in (action_admitted(), evidence(now), admitted("reference")):
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            auth,
                            reviewed_at=now - timedelta(hours=1),
                            valid_from=now - timedelta(hours=2),
                            valid_until=now + timedelta(hours=2),
                            quota={**auth.quota, "requests_per_minute": 200},
                        )
                    )
                )
            )
    settings = SchedulerSettings(
        env="test",
        database_url=str(engine.url),
        redis_url="redis://:test@127.0.0.1:56379/0",
        alpaca_api_key="synthetic",
        alpaca_secret_key="synthetic",
    )
    settings = settings.model_copy(
        update={
            "stock_actions_enabled": True,
            "stock_actions_coverage_start": baseline,
            "stock_actions_segment_days": 100,
        }
    )
    try:
        yield factory, settings, baseline
    finally:
        async with factory.begin() as db:
            for model in (StockActionObservation, StockDividendEntitlement):
                await db.execute(delete(model))
            await db.execute(update(StockActionEvent).values(current_revision_id=None))
            await db.execute(delete(StockActionRevision))
            await db.execute(delete(StockActionSource))
            await db.execute(delete(StockActionEvent))
            await db.execute(delete(StockActionState))
            for cid, pid, checked in saved:
                await db.execute(
                    update(StockInstrument)
                    .where(StockInstrument.coin_id == cid)
                    .values(provider_asset_id=pid, provider_verified_at=checked)
                )
        async for key in redis_client.scan_iter(match="sim:stock:actions:*"):
            await redis_client.delete(key)


async def states(factory):
    async with factory() as db:
        return (
            (await db.execute(select(StockActionState).order_by(StockActionState.coin_id)))
            .scalars()
            .all()
        )


async def test_reviewed_operator_action_scope_is_usable_by_scheduler(
    engine, finance_0026, tmp_path, monkeypatch
):
    now = datetime.now(UTC)
    origin = now - timedelta(minutes=4)
    rights = tuple(
        right.model_copy(update={"reviewed_at": origin, "valid_until": now + timedelta(hours=2)})
        for right in _rights()
    )
    async with engine.begin() as admin:
        await admin.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        raw = await admin.get_raw_connection()
        await raw.driver_connection.execute(GRANTS_0026_SQL)
    async with finance_0026.begin() as db:
        for right in rights:
            db.add(
                StockCatalogAdmission(
                    **right.model_dump(mode="json", exclude={"reviewed_at", "valid_until"}),
                    reviewed_at=right.reviewed_at,
                    valid_until=right.valid_until,
                    scope={},
                )
            )
        db.add(StockDataAdmission(**asdict(evidence(now))))
    generation = await _publish(finance_0026, _manifest(origin, rights=rights), None, now=origin)
    listing = await _listing(finance_0026, generation.generation_id, "FQA")
    execution = await _reviewed_grant(finance_0026, listing, FIRST_ASSET, origin)
    async with finance_0026.begin() as db:
        grant = await db.get(StockCatalogAdmission, execution)
        assert grant is not None
        grant.is_fixture = False
    binding = await _promote(finance_0026, listing, execution, origin, allow_fixture=False)
    monkeypatch.setenv("STOCK_DATA_ACCOUNT", ACCOUNT)
    monkeypatch.setenv("STOCK_DATA_SERVER", SERVER)
    packet = tmp_path / "synthetic-approval.json"
    command = ["admit", str(packet), "--expect-generation", str(generation.generation_id)]
    base_scope = {
        "account": ACCOUNT,
        "server": SERVER,
        "feed": "alpaca-corporate-actions",
        "catalog_id": str(binding.catalog_id),
        "listing_id": str(binding.listing_id),
        "provider_asset_id": binding.provider_asset_id,
    }
    terms, reviewed = dividend_wire_facts(
        origin,
        now,
        binding.provider_symbol,
        binding.provider_asset_id,
        binding.listing_exchange,
        catalog=(binding.catalog_id, binding.listing_id),
    )
    scope = {
        **base_scope,
        "all_us_replay_ingress": True,
        "known_id_recheck": True,
        "replay_region": "us",
        "rest_symbols": [binding.provider_symbol],
        "history_start": origin.date().isoformat(),
        "future_through": (now.date() + timedelta(days=90)).isoformat(),
        "mutation_start": origin.isoformat(),
        "requests_per_minute": 12,
        "symbols_per_request": 1,
        "max_response_bytes": 65536,
        "dividend_evidence": [reviewed],
    }

    def packet_with(scope):
        raw = json.dumps(
            {
                "version": 1,
                "admissions": [
                    {
                        "artifact": "catalog_actions",
                        "reference": "Synthetic reviewed exact action authority",
                        "reviewed_at": origin.isoformat(),
                        "valid_until": (now + timedelta(hours=1)).isoformat(),
                        "fields": CATALOG_ACTION_FIELDS,
                        "scope": scope,
                    }
                ],
            }
        )
        packet.write_text(raw)
        return _sha(raw)

    async with finance_0026() as db:
        migrator = db.bind
    for bad_scope in (base_scope, {**scope, "rest_symbols": ["OTHER"]}):
        packet_with(bad_scope)
        with pytest.raises(ValueError):
            await stock_catalog_import._admit(migrator, stock_catalog_import._args(command))
    digest = packet_with(scope)
    review = await stock_catalog_import._admit(migrator, stock_catalog_import._args(command))
    assert review == {"disposition": "reviewed", "packet_sha256": digest, "count": 1}
    async with finance_0026() as db:
        assert (
            await db.scalar(
                select(StockCatalogAdmission.id).where(
                    StockCatalogAdmission.artifact == "catalog_actions"
                )
            )
            is None
        )
    applied = await stock_catalog_import._admit(
        migrator,
        stock_catalog_import._args([*command, "--apply", "--expected-packet-sha", digest]),
    )
    async with engine.connect() as connection, AsyncSession(connection) as scheduler:
        await scheduler.execute(text("SET LOCAL ROLE birja_scheduler"))
        authority = await load_catalog_action_authority(
            scheduler, binding.coin_id, now, account=ACCOUNT, server=SERVER
        )
    assert authority is not None and authority.policy is not None
    assert applied["admission_ids"] == [str(authority.admission_id)]
    assert authority.policy.rest_symbols == (binding.provider_symbol,)
    assert authority.policy.requests_per_minute == 12
    assert authority.policy.mutation_start == origin
    assert authority.dividend_evidence[0].provider_event_id == terms["id"]


def dividend_wire_facts(origin, now, symbol, asset, exchange, *, catalog=None):
    day = next(
        session.session_date.isoformat()
        for session in build_sessions(now, evidence(now))
        if session.exchange == exchange and session.opens_at and session.opens_at > now
    )
    reviewed = {
        key: value
        for key, value in REVIEWED_DIVIDEND.items()
        if key not in {"catalog_id", "listing_id"}
    }
    reviewed.update(
        provider_event_id=str(uuid4()),
        provider_asset_id=asset,
        symbol=symbol,
        exchange="XNYS" if exchange == "NYSE" else "XNAS",
        process_date=now.date().isoformat(),
        ex_date=day,
        record_date=day,
        payable_date=day,
        rate="0.25000001",
        reviewed_at=origin.isoformat(),
        valid_until=(now + timedelta(hours=1)).isoformat(),
    )
    if catalog:
        reviewed.update(catalog_id=str(catalog[0]), listing_id=str(catalog[1]))
    wire = {
        "id": reviewed["provider_event_id"],
        "symbol": symbol,
        "process_date": reviewed["process_date"],
        "ex_date": day,
        "record_date": day,
        "payable_date": day,
        "currency": "",
        "rate": 0.25000001,
        "foreign": False,
        "special": False,
    }
    return wire, reviewed


def dividend_due_session_open(now: datetime) -> datetime:
    payable_day = now.astimezone(ZoneInfo("America/New_York")).date()
    # A regular US opening and its trading date share a UTC civil date.
    return min(now - timedelta(seconds=1), datetime.combine(payable_day, time.max, UTC))


@pytest_asyncio.fixture
async def catalog_monitor(engine, finance_0026, redis_client, request, clean_account_attempts):
    now = datetime.now(UTC)
    scenario = getattr(request, "param", 0)
    payable = scenario == "payable_dividend"
    cold_book = scenario == "cold_book"
    origin = (dividend_due_session_open(now) if payable else now) - timedelta(
        minutes=20 if cold_book else 4
    )
    additional = tuple(
        (f"FDA{offset}", f"fixture-demand-{offset}")
        for offset in range(0 if payable or cold_book else scenario)
    )
    generation = await _publish(
        finance_0026,
        _manifest(origin, nasdaq=(("FQA", "fixture-nasdaq"), *additional)),
        None,
        now=origin,
    )
    listing = await _listing(finance_0026, generation.generation_id, "FQA")
    execution = await _reviewed_grant(
        finance_0026,
        listing,
        FIRST_ASSET,
        origin,
        asset_valid_until=now + timedelta(hours=4) if payable else None,
    )
    binding = await _promote(finance_0026, listing, execution, origin)
    async with finance_0026.begin() as db:
        db.add(StockDataAdmission(**asdict(evidence(now))))
        admission = StockCatalogAdmission(
            artifact="catalog_actions",
            reference="Fixture expanded monitoring rights",
            is_fixture=True,
            reviewed_at=origin,
            valid_until=now + timedelta(hours=2),
            fields=CATALOG_ACTION_FIELDS,
            scope={
                "account": ACCOUNT,
                "server": SERVER,
                "feed": "alpaca-corporate-actions",
                "catalog_id": str(binding.catalog_id),
                "listing_id": str(binding.listing_id),
                "provider_asset_id": binding.provider_asset_id,
                "history_start": origin.date().isoformat(),
                "future_through": (now.date() + timedelta(days=90)).isoformat(),
                "mutation_start": origin.isoformat(),
                "rest_symbols": ["FQA"],
                "symbols_per_request": 8,
                "requests_per_minute": 200,
                "max_response_bytes": 262144,
                "known_id_recheck": True,
                "all_us_replay_ingress": True,
                "replay_region": "us",
            },
        )
        db.add(admission)
        await db.flush()
        admission_id = admission.id
        grant = await db.get(StockCatalogAdmission, execution)
        assert grant is not None
        grant.revoked_at = now
    if additional:
        for offset, ticker in enumerate([*(ticker for ticker, _ in additional), "FQN"], start=3):
            extra_listing = await _listing(finance_0026, generation.generation_id, ticker)
            extra_asset = f"31000000-1234-4567-b89a-{offset:012}"
            extra_grant = await _reviewed_grant(finance_0026, extra_listing, extra_asset, origin)
            extra = await _promote(finance_0026, extra_listing, extra_grant, origin)
            async with finance_0026.begin() as db:
                db.add(
                    StockCatalogAdmission(
                        artifact=admission.artifact,
                        reference=f"Fixture actions for {ticker}",
                        is_fixture=True,
                        reviewed_at=admission.reviewed_at,
                        valid_until=admission.valid_until,
                        fields=admission.fields,
                        scope={
                            **admission.scope,
                            "catalog_id": str(extra.catalog_id),
                            "listing_id": str(extra.listing_id),
                            "provider_asset_id": extra.provider_asset_id,
                            "rest_symbols": [ticker],
                        },
                    )
                )
    settings = SchedulerSettings(
        env="test",
        database_url=str(engine.url),
        redis_url="redis://:test@127.0.0.1:56379/0",
        alpaca_api_key="synthetic",
        alpaca_secret_key="synthetic",
        stock_actions_enabled=True,
        stock_actions_coverage_start=origin,
    ).model_copy(update={"stock_actions_segment_days": 100})
    try:
        yield finance_0026, settings, origin, binding, admission_id
    finally:
        for key in (stock_actions.LOCK_KEY, stock_actions.WINDOW_KEY, _key(ACCOUNT, SERVER)):
            await redis_client.delete(key)


async def test_catalog_action_window_resumes_exact_page_and_proves_coverage(
    catalog_monitor, redis_client
):
    factory, settings, origin, binding, admission = catalog_monitor
    settings.stock_actions_max_attempts = 1
    page = "resume-catalog-page"

    async def monitor_selected(http):
        return await cycle(
            (factory, settings, origin), redis_client, http, catalog_redis=redis_client
        )

    async def select_listing(listing_id):
        await record_catalog_action_interest(
            redis_client,
            account=ACCOUNT,
            server=SERVER,
            catalog_id=binding.catalog_id,
            listing_id=listing_id,
        )

    def rest_reply(request):
        assert request.url.params["symbols"] == "FQA"
        assert request.url.params["data_quality"] == "all"
        continuation = None if request.url.params.get("page_token") == page else page
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": continuation})

    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions").mock(
            side_effect=rest_reply
        )
        replay = router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200,
            content=b"",
            headers={"content-type": "text/event-stream"},
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            await select_listing(binding.listing_id + 1)
            await monitor_selected(http)
            assert rest.call_count == 0 and replay.call_count == 0
            await redis_client.delete(stock_actions.WINDOW_KEY)
            await select_listing(binding.listing_id)
            assert (await monitor_selected(http)).status == "source_error"
            async with factory() as db:
                coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
                state = await db.get(StockActionState, binding.coin_id)
                assert (
                    coverage is not None
                    and coverage.cursor == page
                    and coverage.valid_until is None
                )
                assert (
                    state is not None
                    and state.health == "reconciling"
                    and state.valid_until is None
                )
            assert rest.call_count == 1 and replay.call_count == 0
            async with factory() as db:
                previous_listing = await db.get(StockCatalogListing, binding.listing_id)
                previous_grant = await db.get(StockCatalogAdmission, admission)
            assert previous_listing is not None and previous_grant is not None
            added_listing = await _listing(factory, previous_listing.generation_id, "FQN")
            added_execution = await _reviewed_grant(factory, added_listing, OTHER_ASSET, origin)
            added = await _promote(factory, added_listing, added_execution, origin)
            async with factory.begin() as db:
                db.add(
                    StockCatalogAdmission(
                        artifact=previous_grant.artifact,
                        reference="Fixture newly selected issue",
                        is_fixture=True,
                        reviewed_at=previous_grant.reviewed_at,
                        valid_until=previous_grant.valid_until,
                        fields=previous_grant.fields,
                        scope={
                            **previous_grant.scope,
                            "catalog_id": str(added.catalog_id),
                            "listing_id": str(added.listing_id),
                            "provider_asset_id": added.provider_asset_id,
                            "rest_symbols": ["FQN"],
                        },
                    )
                )
            settings.stock_actions_max_attempts = 4
            await redis_client.delete(stock_actions.WINDOW_KEY, _key(ACCOUNT, SERVER))
            assert (await monitor_selected(http)).status == "ok"
    assert rest.call_count == 2 and rest.calls.last.request.url.params["page_token"] == page
    assert replay.call_count == 1
    async with factory() as db:
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        state = await db.get(StockActionState, binding.coin_id)
        assert coverage is not None and state is not None and state.health == "current"
        assert coverage.journal_origin == state.journal_start_at == origin
        assert coverage.admission_id == state.admission_generation == admission
        assert coverage.valid_until == state.valid_until and coverage.valid_until is not None
        assert coverage.covered_until == state.covered_until and coverage.covered_until > origin
        assert await db.get(StockCatalogActionCoverage, added.coin_id) is None


@pytest.mark.parametrize("catalog_monitor", [1], indirect=True)
async def test_catalog_action_window_publishes_two_selected_stocks(catalog_monitor, redis_client):
    factory, settings, origin, binding, _ = catalog_monitor
    async with factory() as db:
        peer = await db.scalar(
            select(StockCatalogInstrument)
            .where(StockCatalogInstrument.coin_id != binding.coin_id)
            .order_by(StockCatalogInstrument.coin_id)
        )
    assert peer is not None
    for selected in (binding, peer):
        await record_catalog_action_interest(
            redis_client,
            account=ACCOUNT,
            server=SERVER,
            catalog_id=selected.catalog_id,
            listing_id=selected.listing_id,
        )

    with respx.mock() as router:
        snapshot = router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle(
                (factory, settings, origin), redis_client, http, catalog_redis=redis_client
            )
        assert result.status == "ok"
        assert snapshot.call_count == 1
        assert set(snapshot.calls.last.request.url.params["symbols"].split(",")) == {"FDA0", "FQA"}

    async with factory() as db:
        for selected in (binding, peer):
            state = await db.get(StockActionState, selected.coin_id)
            coverage = await db.get(StockCatalogActionCoverage, selected.coin_id)
            assert state is not None and coverage is not None
            assert state.health == "current"
            assert state.covered_until == coverage.covered_until
            assert state.valid_until == coverage.valid_until and state.valid_until is not None


@pytest.mark.parametrize(
    ("catalog_monitor", "book"),
    [
        ("cold_book", "empty"),
        ("cold_book", "uninitialized"),
        ("cold_book", "holding"),
        ("cold_book", "history"),
        ("cold_book", "verified"),
        (0, "recent"),
    ],
    indirect=["catalog_monitor"],
)
async def test_catalog_opening_journal_advances_only_without_existing_ownership(
    catalog_monitor, redis_client, engine, book
):
    factory, settings, origin, binding, admission_id = catalog_monitor
    checked = datetime.now(UTC)
    scope = {"account": ACCOUNT, "server": SERVER}
    async with engine.begin() as admin:
        raw = await admin.get_raw_connection()
        await raw.driver_connection.execute(GRANTS_0026_SQL)
    async with factory.begin() as db:
        state = await db.get(StockActionState, binding.coin_id)
        state.journal_start_at = state.complete_from = origin
        state.health = "reconciling"
        state.staged_continuation = {"target_until": checked.isoformat()}
        covered = origin + timedelta(minutes=1) if book == "verified" else None
        if covered is not None:
            state.coverage_start, state.covered_until = origin, covered
        if book != "uninitialized":
            db.add(
                StockCatalogActionCoverage(
                    coin_id=binding.coin_id,
                    catalog_id=binding.catalog_id,
                    listing_id=binding.listing_id,
                    admission_id=admission_id,
                    journal_origin=origin,
                    observed_at=checked,
                    coverage_start=origin if covered is not None else None,
                    covered_until=covered,
                )
            )
        if book in {"holding", "history"}:
            owner = await db.scalar(
                text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
                {"email": f"opening-journal-{uuid4()}@example.test"},
            )
            root = await db.scalar(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
            if book == "holding":
                db.add(
                    Holding(user_id=owner, portfolio_id=root, coin_id=binding.coin_id, quantity=1)
                )
            else:
                await acquire_stock_gate(db, binding.coin_id)
                db.add(
                    StockOwnershipMovement(
                        coin_id=binding.coin_id,
                        user_id=owner,
                        portfolio_id=root,
                        sequence=1,
                        economic_at=origin,
                        recorded_at=origin,
                        quantity=1,
                        before_quantity=0,
                        after_quantity=1,
                        before_basis=0,
                        after_basis=25,
                        unit_epoch=0,
                        cause_kind="opening",
                        causal_key="fixture-opening-journal-history",
                    )
                )

    async with engine.connect() as connection, AsyncSession(connection) as db, db.begin():
        await db.execute(text("SET LOCAL ROLE birja_scheduler"))
        previous = await load_catalog_action_authority(
            db, binding.coin_id, checked, allow_fixture=True, **scope
        )
        assert previous is not None and previous.journal_origin == origin
        authority = await stock_actions._start_empty_catalog_journal(db, previous, scope)
        state = await db.get(StockActionState, binding.coin_id)
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert state.valid_until is None
        assert state.journal_start_at == state.complete_from == authority.journal_origin
        if book == "uninitialized":
            assert coverage is None
        else:
            assert (
                coverage.valid_until is None and coverage.journal_origin == authority.journal_origin
            )
        if book in {"holding", "history", "verified", "recent"}:
            assert authority == previous
            assert state.staged_continuation == {"target_until": checked.isoformat()}
            return
        assert state.staged_continuation == {}
        assert checked - stock_actions.CATALOG_OPENING_REPLAY <= authority.journal_origin < checked
        assert await stock_actions._start_empty_catalog_journal(db, authority, scope) == authority

    await demand_action_scope(catalog_monitor, redis_client)
    with respx.mock() as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        replay = router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"Content-Type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle((factory, settings, origin), redis_client, http)).status == "ok"
        assert replay.calls.last.request.url.params["since"] == authority.journal_origin.isoformat()
    async with factory() as db:
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert coverage.journal_origin == authority.journal_origin
        assert coverage.valid_until > checked


@pytest.mark.parametrize("catalog_monitor", ["cold_book"], indirect=True)
@pytest.mark.parametrize("change", ["before_lock", "revoked", "scope_changed"])
async def test_catalog_opening_journal_rolls_back_if_authority_changes(
    catalog_monitor, monkeypatch, change
):
    factory, _, origin, binding, _ = catalog_monitor
    scope = {"account": ACCOUNT, "server": SERVER}
    async with factory() as db:
        previous = await load_catalog_action_authority(
            db, binding.coin_id, datetime.now(UTC), allow_fixture=True, **scope
        )
        assert previous is not None and previous.journal_origin == origin
    changed = replace(previous, admission_id=previous.admission_id + 1)
    observed = {
        "before_lock": [changed],
        "revoked": [previous, None],
        "scope_changed": [previous, changed],
    }[change]
    load = AsyncMock(side_effect=observed)
    monkeypatch.setattr(stock_actions, "load_catalog_action_authority", load)

    with pytest.raises(stock_actions.ActionError, match="admission_changed"):
        async with factory.begin() as db:
            await stock_actions._start_empty_catalog_journal(db, previous, scope)
    assert load.await_count == len(observed)
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        assert state.journal_start_at is None and state.complete_from is None
        assert state.valid_until is None


@pytest.mark.parametrize("catalog_monitor", ["cold_book"], indirect=True)
@pytest.mark.parametrize("lease", [[None], ["owner", None]])
async def test_catalog_opening_journal_aborts_when_worker_loses_lease(
    catalog_monitor, monkeypatch, lease
):
    factory, settings, origin, binding, _ = catalog_monitor
    scope = {"account": ACCOUNT, "server": SERVER}
    async with factory() as db:
        previous = await load_catalog_action_authority(
            db, binding.coin_id, datetime.now(UTC), allow_fixture=True, **scope
        )
        assert previous is not None and previous.journal_origin == origin

    async def lookup(db, coin_id, checked, *, allow_fixture, **scope):
        assert allow_fixture is False
        authority = await load_catalog_action_authority(
            db, coin_id, checked, allow_fixture=True, **scope
        )
        return replace(authority, is_fixture=False) if authority is not None else None

    cache = SimpleNamespace(get=AsyncMock(side_effect=lease))
    monkeypatch.setattr(stock_actions, "load_catalog_action_authority", lookup)
    async with httpx.AsyncClient(trust_env=False) as http, respx.mock() as router:
        with pytest.raises(stock_actions.ActionError, match="lease"):
            await stock_actions._refresh_catalog(
                factory,
                cache,
                http,
                settings,
                "owner",
                lambda: datetime.now(UTC),
                ActionBudget(),
                (replace(previous, is_fixture=False),),
            )
        assert not router.calls
    assert cache.get.await_count == len(lease)
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        assert state.journal_start_at is None and state.complete_from is None
        assert state.valid_until is None


async def test_catalog_action_candidates_keep_only_active_positive_holdings_when_unselected(
    catalog_monitor,
):
    factory, _, _, binding, _ = catalog_monitor
    async with factory() as db:
        now = datetime.now(UTC)

        async def candidates():
            return await catalog_action_candidates(
                db, now, account=ACCOUNT, server=SERVER, allow_fixture=True, selected=()
            )

        owner = await db.scalar(
            text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
            {"email": f"monitor-{uuid4()}@example.test"},
        )
        root = await db.scalar(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
        holding = Holding(user_id=owner, portfolio_id=root, coin_id=binding.coin_id, quantity=0)
        db.add(holding)
        await db.flush()
        assert await candidates() == ()
        holding.quantity = 1
        await db.flush()
        assert [item.binding.coin_id for item in await candidates()] == [binding.coin_id]
        holding.quantity = 0
        await acquire_stock_gate(db, binding.coin_id)
        db.add(
            StockOwnershipMovement(
                coin_id=binding.coin_id,
                user_id=owner,
                portfolio_id=root,
                sequence=1,
                economic_at=now - timedelta(days=1),
                recorded_at=now - timedelta(days=1),
                quantity=1,
                before_quantity=0,
                after_quantity=1,
                before_basis=0,
                after_basis=25,
                unit_epoch=0,
                cause_kind="opening",
                causal_key="fixture-past-exposure",
            )
        )
        await db.flush()
        assert [item.binding.coin_id for item in await candidates()] == [binding.coin_id]
        await db.execute(
            text("UPDATE accounts SET closed_at=:now WHERE id=:root"), {"now": now, "root": root}
        )
        assert await candidates() == ()


@pytest.mark.parametrize("catalog_monitor", [7], indirect=True)
async def test_catalog_action_candidates_reserve_space_for_current_selection(catalog_monitor):
    factory, _, _, original, _ = catalog_monitor
    now = datetime.now(UTC)
    async with factory() as db:
        instruments = (
            await db.scalars(
                select(StockCatalogInstrument).order_by(StockCatalogInstrument.coin_id)
            )
        ).all()
        assert len(instruments) == 9
        *held, selected = instruments
        owner = await db.scalar(
            text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
            {"email": f"monitor-{uuid4()}@example.test"},
        )
        root = await db.scalar(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
        db.add_all(
            Holding(user_id=owner, portfolio_id=root, coin_id=item.coin_id, quantity=1)
            for item in held
        )
        state = await db.get(StockActionState, original.coin_id)
        assert state is not None
        scope = {"account": ACCOUNT, "server": SERVER, "allow_fixture": True}
        selection = ((selected.catalog_id, selected.listing_id),)

        async def candidates():
            await db.flush()
            return [
                row.binding.coin_id
                for row in await catalog_action_candidates(db, now, selected=selection, **scope)
            ]

        current = await candidates()
        assert len(current) == 8 and current[0] == selected.coin_id
        assert sum(item.coin_id in current for item in held) == 7
        db.add(Holding(user_id=owner, portfolio_id=root, coin_id=selected.coin_id, quantity=1))
        current = await candidates()
        assert len(current) == 8 and current[0] == selected.coin_id
        assert sum(item.coin_id in current for item in held) == 7
        state.staged_continuation = {
            "target_until": (now - timedelta(seconds=5)).isoformat(),
            "policy_key": "fixture-active-window",
        }
        assert await candidates() == [original.coin_id]
        state.staged_continuation = {
            **state.staged_continuation,
            "target_until": (now - timedelta(minutes=5)).isoformat(),
        }
        assert (await candidates())[0] == selected.coin_id

        selected_state = await db.get(StockActionState, selected.coin_id)
        peer_state = await db.get(StockActionState, held[-1].coin_id)
        assert selected_state is not None and peer_state is not None
        old_selection = {
            "target_until": (now - timedelta(minutes=10)).isoformat(),
            "policy_key": "requested-window",
        }
        selected_state.staged_continuation = old_selection
        peer_state.staged_continuation = old_selection.copy()
        assert set(await candidates()) == {selected.coin_id, held[-1].coin_id}


async def test_catalog_default_refresh_preserves_complete_lease_until_real_gap(
    catalog_monitor, redis_client
):
    factory, settings, origin, binding, _ = catalog_monitor
    settings.stock_actions_segment_days = 31
    leases = []
    gap = False
    capped = False

    async def replay_reply(request):
        if leases:
            async with factory() as db:
                state = await db.get(StockActionState, binding.coin_id)
                coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
                assert state is not None and coverage is not None
                assert state.health == "current"
                assert (state.epoch, state.valid_until) == leases[-1]
                assert state.valid_until == coverage.valid_until
                assert state.covered_until == coverage.covered_until
                assert request.url.params["since"] == coverage.covered_until.isoformat()
        if capped:
            return httpx.Response(
                200,
                content=b" " * (settings.stock_actions_max_response_bytes + 1),
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(
            200,
            content=b"",
            headers={"content-type": "application/json" if gap else "text/event-stream"},
        )

    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        replay = router.get(url__startswith="https://stream.data.alpaca.markets/").mock(
            side_effect=replay_reply
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            for _ in range(2):
                await redis_client.delete(stock_actions.WINDOW_KEY)
                assert (await cycle((factory, settings, origin), redis_client, http)).status == "ok"
                async with factory() as db:
                    state = await db.get(StockActionState, binding.coin_id)
                    assert state is not None and state.valid_until is not None
                    assert state.health == "current"
                    leases.append((state.epoch, state.valid_until))
            assert leases[1][0] == leases[0][0]
            assert leases[1][1] > leases[0][1]
            assert rest.call_count == 3 and replay.call_count == 2
            capped = True
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (
                await cycle((factory, settings, origin), redis_client, http)
            ).status == "source_error"
            async with factory() as db:
                partial = await db.get(StockActionState, binding.coin_id)
                assert partial is not None and partial.staged_continuation is not None
                assert (partial.epoch, partial.valid_until) == leases[-1]
                staged = partial.staged_continuation
                assert (
                    datetime.fromisoformat(staged["replay_at"])
                    < datetime.fromisoformat(staged["replay_end"])
                    < datetime.fromisoformat(staged["target_until"])
                )
            capped = False
            gap = True
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (
                await cycle((factory, settings, origin), redis_client, http)
            ).status == "source_error"
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert state is not None and coverage is not None
        assert state.health == "reconciling"
        assert state.valid_until is None and coverage.valid_until is None
        assert state.epoch > leases[-1][0]


async def test_catalog_action_scope_without_replay_ingress_keeps_first_fill_held(
    catalog_monitor, redis_client
):
    factory, settings, origin, binding, admission = catalog_monitor
    async with factory.begin() as db:
        grant = await db.get(StockCatalogAdmission, admission)
        assert grant is not None
        grant.scope = {**grant.scope, "all_us_replay_ingress": False}
    with respx.mock() as router:
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (
                await cycle((factory, settings, origin), redis_client, http)
            ).status == "source_error"
    assert not router.calls
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        assert state is not None and state.health == "unknown" and state.valid_until is None
        assert await db.get(StockCatalogActionCoverage, binding.coin_id) is None


@pytest.mark.parametrize(
    "problem",
    [
        "missing_state",
        "incomplete_journal",
        "unproved_owned_book",
        "lost_lease",
        "admission_before_preparing",
        "admission_at_preparation",
        "date_scope",
        "account_quota",
        "publication_epoch",
    ],
)
async def test_catalog_cycle_holds_incomplete_state_or_lost_authority(
    catalog_monitor, redis_client, monkeypatch, problem
):
    factory, settings, origin, binding, admission_id = catalog_monitor
    async with factory.begin() as db:
        state = await db.get(StockActionState, binding.coin_id)
        assert state is not None
        if problem == "incomplete_journal":
            state.journal_start_at = origin
            state.complete_from = None
        elif problem == "unproved_owned_book":
            owner = await db.scalar(
                text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
                {"email": f"monitor-{uuid4()}@example.test"},
            )
            root = await db.scalar(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
            db.add(
                Holding(
                    user_id=owner,
                    portfolio_id=root,
                    coin_id=binding.coin_id,
                    quantity=1,
                    cost_basis=25,
                )
            )
        elif problem == "date_scope":
            grant = await db.get(StockCatalogAdmission, admission_id)
            assert grant is not None
            grant.scope = grant.scope | {"future_through": origin.date().isoformat()}

    if problem == "missing_state":
        real_get = AsyncSession.get

        async def missing_state(db, model, identity, *args, **kwargs):
            value = await real_get(db, model, identity, *args, **kwargs)
            if model is StockActionState and identity == binding.coin_id:
                assert value is not None
                return None
            return value

        monkeypatch.setattr(AsyncSession, "get", missing_state)
    elif problem == "lost_lease":
        real_get = redis_client.get

        async def no_owned_lock(key):
            return None if key == stock_actions.LOCK_KEY else await real_get(key)

        monkeypatch.setattr(redis_client, "get", no_owned_lock)
    elif problem in ("admission_before_preparing", "admission_at_preparation"):
        calls = 0

        async def reload_authority(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == (1 if problem == "admission_before_preparing" else 2):
                return None
            return await load_catalog_action_authority(*args, **kwargs)

        monkeypatch.setattr(stock_actions, "load_catalog_action_authority", reload_authority)
    elif problem == "account_quota":

        async def exhausted(*_args, **_kwargs):
            return False

        monkeypatch.setattr(stock_actions, "reserve_account_attempt", exhausted)

    async def provider_page(_request):
        assert problem == "publication_epoch"
        async with factory.begin() as db:
            state = await db.get(StockActionState, binding.coin_id)
            assert state is not None
            state.epoch += 1
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})

    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions").mock(
            side_effect=provider_page
        )
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle((factory, settings, origin), redis_client, http)
    assert result.status == "source_error"
    assert rest.call_count == (1 if problem == "publication_epoch" else 0)
    async with factory() as db:
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert coverage is None or (coverage.valid_until is None and coverage.covered_until is None)


async def test_catalog_action_quota_is_bounded_without_starving_legacy_scope(
    catalog_monitor, redis_client, monkeypatch
):
    factory, settings, origin, binding, _ = catalog_monitor
    async with factory.begin() as db:
        for grant in (action_admitted(), admitted("reference")):
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            grant,
                            reviewed_at=origin,
                            valid_from=origin,
                            valid_until=origin + timedelta(hours=1),
                        )
                    )
                )
            )
    settings.stock_actions_max_attempts = 8
    statuses = iter(("ok", "locked"))
    quotas = []

    async def catalog(
        _factory, _redis, _http, _settings, _token, _now, budget, authorities, *, reserve_featured
    ):
        assert reserve_featured is True
        assert [a.binding.coin_id for a in authorities] == [binding.coin_id]
        quotas.append((budget.max_attempts, budget.max_mutations, budget.max_total_bytes))
        budget.attempts = 1
        budget.mutations = budget.max_mutations + 1
        raise stock_actions.ActionError("source_gap")

    async def legacy(_factory, _redis, _http, _settings, _token, _now, budget):
        quotas.append((budget.max_attempts, budget.max_mutations, budget.max_total_bytes))
        assert budget.attempts == 1
        assert budget.mutations == 513
        return stock_actions.CycleResult(next(statuses))

    monkeypatch.setattr(stock_actions, "_refresh_catalog", catalog)
    monkeypatch.setattr(stock_actions, "_refresh", legacy)
    with respx.mock() as router:
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (
                await cycle((factory, settings, origin), redis_client, http)
            ).status == "source_error"
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle((factory, settings, origin), redis_client, http)).status == "locked"
    assert quotas == [(4, 512, 524288), (8, 1024, 1048576)] * 2 and not router.calls


async def test_catalog_renewed_review_rechecks_retained_event_id(catalog_monitor, redis_client):
    factory, settings, origin, binding, admission_id = catalog_monitor
    now = datetime.now(UTC)
    async with factory() as db:
        authority = await load_catalog_action_authority(
            db, binding.coin_id, now, account=ACCOUNT, server=SERVER, allow_fixture=True
        )
    assert authority is not None
    # An action before the journal origin is intentionally excluded from an empty book.
    ex_date = next(
        session.session_date.isoformat()
        for session in build_sessions(now, authority.calendar)
        if session.exchange == binding.listing_exchange
        and session.opens_at is not None
        and session.opens_at > now
    )
    identity = str(uuid4())
    terms = {
        "id": identity,
        "symbol": authority.ticker,
        "process_date": now.date().isoformat(),
        "ex_date": ex_date,
        "record_date": ex_date,
        "payable_date": ex_date,
        "currency": "USD",
        "rate": 0.25,
        "sub_type": "ordinary",
        "foreign": False,
        "special": False,
        "due_bills": False,
    }
    requested_ids = []
    renewed = False

    def source(request):
        ids = request.url.params.get("ids")
        if ids is not None:
            requested_ids.append(ids)
        return httpx.Response(
            200,
            json={
                "corporate_actions": {"cash_dividends": [terms]}
                if ids is None or not renewed
                else {},
                "next_page_token": None,
            },
        )

    with respx.mock(assert_all_called=False) as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=source)
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle((factory, settings, origin), redis_client, http)).status == "ok"
            async with factory.begin() as db:
                old = await db.get(StockCatalogAdmission, admission_id)
                assert old is not None
                old.revoked_at = datetime.now(UTC)
                replacement = StockCatalogAdmission(
                    artifact=old.artifact,
                    reference="Synthetic renewed exact action scope",
                    is_fixture=True,
                    reviewed_at=old.revoked_at,
                    valid_until=old.valid_until,
                    fields=old.fields,
                    scope=old.scope,
                )
                db.add(replacement)
                await db.flush()
                renewed_id = replacement.id
            renewed = True
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (
                await cycle((factory, settings, origin), redis_client, http)
            ).status == "source_error"
    assert requested_ids == [identity, identity]
    async with factory() as db:
        source_count = await db.scalar(text("SELECT count(*) FROM stock_action_sources"))
        state = await db.get(StockActionState, binding.coin_id)
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert source_count == 1 and state is not None and coverage is not None
        assert state.admission_generation == coverage.admission_id == renewed_id
        assert state.health == "reconciling" and state.valid_until is coverage.valid_until is None


@pytest.mark.parametrize("limit", ["known_ids", "entitlements"])
async def test_catalog_monitor_refuses_truncated_work_sets(
    catalog_monitor, redis_client, monkeypatch, limit
):
    factory, settings, origin, binding, _ = catalog_monitor
    real_execute = AsyncSession.execute

    async def known_or_actual(db, stmt, *args, **kwargs):
        if "SELECT stock_action_sources.id, stock_action_sources.provider_event_id" in str(stmt):
            return [(i + 1, str(i), binding.coin_id) for i in range(1001)]
        return await real_execute(db, stmt, *args, **kwargs)

    async def events_or_actual(db, stmt, *args, **kwargs):
        if "AS entitlement_ready" in str(stmt):
            return SimpleNamespace(all=lambda: [(i, False) for i in range(1001)])
        return await real_execute(db, stmt, *args, **kwargs)

    if limit == "known_ids":
        monkeypatch.setattr(AsyncSession, "execute", known_or_actual)
    else:
        monkeypatch.setattr(AsyncSession, "execute", events_or_actual)
    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle((factory, settings, origin), redis_client, http)
    assert result.status == "source_error"
    assert rest.call_count == (0 if limit == "known_ids" else 1)
    async with factory() as db:
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert coverage is not None and coverage.valid_until is coverage.covered_until is None


@pytest.mark.parametrize("deadline", ["review", "freshness"])
async def test_catalog_monitor_keeps_expired_publication_held(
    catalog_monitor, redis_client, monkeypatch, deadline
):
    factory, settings, origin, binding, _ = catalog_monitor
    real_clock, real_persist = stock_actions._clock, stock_actions.persist_action_batch
    completion_time = None

    async def after_persist(db, batch, authority, *, catalog, **scope):
        nonlocal completion_time
        result = await real_persist(db, batch, authority, catalog=catalog, **scope)
        completion_time = (
            catalog.valid_until
            if deadline == "review"
            else await real_clock(db)
            + timedelta(seconds=settings.stock_actions_health_max_age_seconds + 1)
        )
        return result

    async def publication_clock(db):
        return completion_time or await real_clock(db)

    monkeypatch.setattr(stock_actions, "_clock", publication_clock)
    monkeypatch.setattr(stock_actions, "persist_action_batch", after_persist)
    with respx.mock(assert_all_called=False) as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle((factory, settings, origin), redis_client, http)
    assert result.status == ("source_error" if deadline == "review" else "ok")
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert state is not None and coverage is not None
        assert state.health == "reconciling" and state.valid_until is coverage.valid_until is None


async def test_catalog_monitor_requires_current_collection_policy(catalog_monitor, redis_client):
    factory, settings, _, binding, _ = catalog_monitor
    now = datetime.now(UTC)
    async with factory() as db:
        reviewed = await load_catalog_action_authority(
            db, binding.coin_id, now, account=ACCOUNT, server=SERVER, allow_fixture=True
        )
    assert reviewed is not None and reviewed.policy is not None
    with respx.mock() as router:
        async with httpx.AsyncClient(trust_env=False) as http:
            with pytest.raises(stock_actions.ActionError, match="admission"):
                await stock_actions._refresh_catalog(
                    factory,
                    redis_client,
                    http,
                    settings,
                    "synthetic-lock",
                    lambda: now,
                    ActionBudget(),
                    (replace(reviewed, policy=None),),
                )
    assert not router.calls


async def test_catalog_action_parser_verifies_explicit_dates_and_keeps_missing_terms_held(
    catalog_monitor,
):
    factory, _, origin, binding, _ = catalog_monitor
    now = datetime.now(UTC)
    async with factory() as db:
        authority = await load_catalog_action_authority(
            db,
            binding.coin_id,
            now,
            account=ACCOUNT,
            server=SERVER,
            allow_fixture=True,
        )
    assert authority is not None
    day = next(
        row.session_date
        for row in build_sessions(now, authority.calendar)
        if row.exchange == binding.listing_exchange
        and row.opens_at is not None
        and row.session_date >= origin.date()
    )
    terms = {
        "id": str(uuid4()),
        "symbol": "FQA",
        "process_date": day.isoformat(),
        "ex_date": day.isoformat(),
        "record_date": day.isoformat(),
        "payable_date": day.isoformat(),
        "currency": "USD",
        "rate": 0.25,
        "sub_type": "ordinary",
        "foreign": False,
        "special": False,
        "due_bills": False,
    }
    incomplete = {name: value for name, value in terms.items() if name != "special"}
    incomplete["id"] = str(uuid4())
    mapping = StockMapping(binding.coin_id, "FQA", binding.provider_asset_id, origin, "NASDAQ")
    with respx.mock() as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200,
            json={
                "corporate_actions": {"cash_dividends": [terms, incomplete]},
                "next_page_token": None,
            },
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await fetch_action_snapshot(
                http,
                (mapping,),
                lambda: (authority,),
                lambda: now,
                ActionBudget(),
                start=day,
                end=day,
                catalog=(authority,),
            )
    assert result.complete and len(result.records) == 2
    assert all(row.dates_verified for row in result.records)
    assert [classify_action(row, catalog_symbol="FQA").kind for row in result.records] == [
        "supported_dividend",
        "uncertain",
    ]


async def test_catalog_action_reader_holds_unreviewed_requests_and_ambiguous_records(
    catalog_monitor,
):
    factory, _, origin, binding, _ = catalog_monitor
    now = datetime.now(UTC)
    async with factory() as db:
        authority = await load_catalog_action_authority(
            db, binding.coin_id, now, account=ACCOUNT, server=SERVER, allow_fixture=True
        )
    assert authority is not None and authority.policy is not None
    mapping = StockMapping(
        binding.coin_id, authority.ticker, binding.provider_asset_id, origin, "NASDAQ"
    )
    identity = str(uuid4())
    day = origin.date()

    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions")
        async with httpx.AsyncClient(trust_env=False) as http:

            async def snapshot(scopes, mappings, *, observed=None, start=day):
                return await fetch_action_snapshot(
                    http,
                    mappings,
                    lambda: observed if observed is not None else scopes,
                    lambda: now,
                    ActionBudget(),
                    start=start,
                    end=day,
                    catalog=scopes,
                )

            unreviewed = await snapshot((authority,), (mapping,), start=day - timedelta(days=1))
            assert unreviewed.reason == "unreviewed_window"
            wrong_mapping = await snapshot((authority,), (replace(mapping, symbol="FQN"),))
            assert wrong_mapping.reason == "invalid_request"
            assert (
                await snapshot((authority,), (mapping,), observed=())
            ).reason == "admission_changed"
            expired = await snapshot((replace(authority, valid_until=now),), (mapping,))
            assert expired.reason == "admission"
            replay = await replay_action_mutations(
                http,
                (mapping,),
                lambda: (authority,),
                lambda: now,
                ActionBudget(),
                since=origin - timedelta(seconds=1),
                until=now,
                catalog=(authority,),
            )
            assert replay.reason == "unreviewed_window" and not router.calls

            entry = {"id": identity, "symbol": authority.ticker, "rate": 0.25, "currency": "USD"}
            rest.respond(
                200,
                json={"corporate_actions": {"cash_dividends": [entry]}, "next_page_token": None},
            )
            missing_date = await snapshot((authority,), (mapping,))
            assert missing_date.uncertain_coin_ids == {binding.coin_id} and not missing_date.records

            ambiguous = replace(authority, ambiguous_symbols=frozenset({authority.ticker}))
            held = await snapshot((ambiguous,), (mapping,))
            assert held.uncertain_coin_ids == {binding.coin_id} and not held.records
            known = await recheck_action_ids(
                http,
                (mapping,),
                lambda: (ambiguous,),
                lambda: now,
                ActionBudget(),
                ids={identity: authority.ticker},
                catalog=(ambiguous,),
            )
            assert known.uncertain_coin_ids == {binding.coin_id} and not known.records

            second = replace(
                authority,
                ticker="FQN",
                binding=replace(
                    binding,
                    coin_id=binding.coin_id + 1,
                    provider_symbol="FQN",
                    provider_asset_id="other-fixture-asset",
                ),
                policy=replace(authority.policy, rest_symbols=("FQN",)),
            )
            second_mapping = replace(
                mapping,
                coin_id=second.binding.coin_id,
                symbol=second.ticker,
                provider_asset_id=second.binding.provider_asset_id,
            )
            rest.respond(
                200,
                json={
                    "corporate_actions": {
                        "cash_dividends": [entry | {"process_date": day.isoformat()}]
                    },
                    "next_page_token": None,
                },
            )
            scoped = await snapshot((authority, second), (mapping, second_mapping))
            assert [record.coin_id for record in scoped.records] == [binding.coin_id]
            rest.respond(
                200,
                json={
                    "corporate_actions": {
                        "cash_dividends": [entry | {"old_symbol": second.ticker}]
                    },
                    "next_page_token": None,
                },
            )
            disputed = await snapshot((authority, second), (mapping, second_mapping))
            assert (
                disputed.uncertain_coin_ids == {binding.coin_id, second.binding.coin_id}
                and not disputed.records
            )


async def cycle(monitor, redis, http, *, catalog_redis=None):
    factory, settings, _ = monitor
    return await stock_actions.run_stock_action_cycle(
        sessionmaker=factory, redis=redis, http=http, settings=settings, catalog_redis=catalog_redis
    )


async def test_complete_snapshot_and_replay_publish_twenty_durable_current_states(
    monitor, redis_client
):
    with respx.mock(assert_all_called=False) as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
            200, json={"corporate_actions": {}, "next_page_token": None}
        )
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle(monitor, redis_client, http)
    rows = await states(monitor[0])
    assert len(rows) == 20
    assert all(row.health == "current" for row in rows), [
        (r.health, r.staged_continuation) for r in rows[:1]
    ]
    assert all(row.covered_until > monitor[2] for row in rows)
    assert result.status == "ok"


async def test_featured_replay_restarts_at_origin_after_reference_renewal(monitor, redis_client):
    factory, _, origin = monitor
    with respx.mock() as router:
        _, replay = routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            original = (await states(factory))[0]
            assert original.covered_until is not None
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            assert (
                replay.calls.last.request.url.params["since"] == original.covered_until.isoformat()
            )

            async with factory.begin() as db:
                reference = await db.scalar(
                    select(StockDataAdmission).where(StockDataAdmission.product == "reference")
                )
                assert reference is not None
                reference.generation += 1

            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            assert replay.calls.last.request.url.params["since"] == origin.isoformat()

    renewed = (await states(factory))[0]
    assert renewed.admission_generation == original.admission_generation
    assert (
        renewed.staged_continuation["last_completed"]["policy_key"]
        != original.staged_continuation["last_completed"]["policy_key"]
    )


async def test_featured_collector_persists_reviewed_forecast_without_first_entitlement(
    monitor, redis_client
):
    factory, _, origin = monitor
    now = datetime.now(UTC)
    async with factory.begin() as db:
        featured = next(
            mapping
            for mapping in await stock_actions.load_stock_catalog(db)
            if mapping.symbol == "AAPL"
        )
        wire, reviewed = dividend_wire_facts(
            origin, now, featured.symbol, featured.provider_asset_id, featured.listing_exchange
        )
        grant = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "actions")
        )
        grant.scope = {**grant.scope, "dividend_evidence": [reviewed]}
        grant.allowed_fields = sorted(set(grant.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS)
    await assert_collector_retains_forecast(monitor, redis_client, wire)


async def test_catalog_collector_persists_reviewed_forecast_without_first_entitlement(
    catalog_monitor, redis_client
):
    factory, settings, origin, binding, admission_id = catalog_monitor
    now = datetime.now(UTC)
    wire, reviewed = dividend_wire_facts(
        origin,
        now,
        binding.provider_symbol,
        binding.provider_asset_id,
        binding.listing_exchange,
        catalog=(binding.catalog_id, binding.listing_id),
    )
    async with factory.begin() as db:
        grant = await db.get(StockCatalogAdmission, admission_id)
        grant.scope = {**grant.scope, "dividend_evidence": [reviewed]}
    await assert_collector_retains_forecast((factory, settings, origin), redis_client, wire)


async def assert_collector_retains_forecast(monitor, redis_client, wire):
    with respx.mock() as router:
        routes(
            router, body={"corporate_actions": {"cash_dividends": [wire]}, "next_page_token": None}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
    async with monitor[0]() as db:
        source = await db.scalar(
            select(StockActionSource).where(StockActionSource.provider_event_id == wire["id"])
        )
        revision = await db.scalar(
            select(StockActionRevision).where(StockActionRevision.source_id == source.id)
        )
        assert revision.classification == "supported_dividend"
        assert revision.normalized_terms["rate"] == "0.25000001"
        assert revision.normalized_terms["dividend_evidence_digest"] == "a" * 64
        assert revision.verified_cutoff > datetime.now(UTC)
        assert not await db.scalar(
            select(StockDividendEntitlement.id).where(
                StockDividendEntitlement.event_id == source.event_id
            )
        )


def routes(router, *, rest_status=200, replay_status=200, body=None):
    rest = router.get("https://data.alpaca.markets/v1/corporate-actions").respond(
        rest_status, json=body or {"corporate_actions": {}, "next_page_token": None}
    )
    replay = router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
        replay_status, content=b"", headers={"content-type": "text/event-stream"}
    )
    return rest, replay


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
async def test_failed_replay_never_publishes_current(monitor, redis_client, status):
    with respx.mock(assert_all_called=False) as router:
        routes(router, replay_status=status)
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle(monitor, redis_client, http)
    rows = await states(monitor[0])
    assert result.status == "source_error"
    assert len(rows) == 20 and all(r.health == "reconciling" for r in rows)
    assert all(r.covered_until is None and r.valid_until is None for r in rows)


async def test_durable_segments_resume_until_future_horizon_complete(monitor, redis_client):
    factory, settings, _ = monitor
    settings.stock_actions_segment_days = 31
    with respx.mock(assert_all_called=False) as router:
        rest, replay = routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            starts = []
            for attempt_cap in (2, 1):
                settings.stock_actions_max_attempts = attempt_cap
                await redis_client.delete(stock_actions.WINDOW_KEY)
                assert (await cycle(monitor, redis_client, http)).status == "source_error"
                rows = await states(factory)
                assert all(r.health == "reconciling" and r.valid_until is None for r in rows)
                starts.append(rest.calls.last.request.url.params["start"])
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            assert len(set(starts)) == 2
            published = await states(factory)
            rest_count = rest.call_count
            replay.respond(503, content=b"", headers={"content-type": "text/event-stream"})
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
            during_failure = await states(factory)
            assert rest.call_count == rest_count
            assert all(r.health == "current" for r in during_failure)
            assert [r.valid_until for r in during_failure] == [r.valid_until for r in published]
            assert [r.epoch for r in during_failure] == [r.epoch for r in published]
            replay.respond(200, content=b"", headers={"content-type": "text/event-stream"})
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            assert rest.call_count == rest_count
    assert all(r.health == "current" for r in await states(factory))


async def test_incomplete_pagination_keeps_start_and_records_continuation(monitor, redis_client):
    with respx.mock(assert_all_called=False) as router:
        routes(router, body={"corporate_actions": {}, "next_page_token": "same-page"})
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
    rows = await states(monitor[0])
    assert all(r.staged_continuation["next_date"] == monitor[2].date().isoformat() for r in rows)
    assert all(r.health == "reconciling" for r in rows)


@pytest.fixture
def action_scope_monitor(request):
    return request.getfixturevalue(request.param)


async def action_scope_state(configured):
    rows = await states(configured[0])
    return next(row for row in rows if len(configured) == 3 or row.coin_id == configured[3].coin_id)


async def demand_action_scope(configured, redis):
    if len(configured) == 3:
        return None
    binding = configured[3]
    await record_catalog_action_interest(
        redis,
        account=ACCOUNT,
        server=SERVER,
        catalog_id=binding.catalog_id,
        listing_id=binding.listing_id,
    )
    return redis


def test_invalid_replay_checkpoint_restarts_at_the_verified_frontier():
    emitted = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=_ulid_millis(CURSOR))
    frontier, target = emitted - timedelta(seconds=1), emitted + timedelta(seconds=1)
    accepted = stock_actions._ReplayCursor(CURSOR, emitted, LAST, emitted)
    fields = accepted.fields()
    assert stock_actions._replay_cursor(fields, frontier, target) == accepted
    cases = (
        {},
        fields | {"position": "invalid"},
        fields | {"at": "invalid"},
        fields | {"at": target.isoformat()},
        fields | {"search": 2},
        fields | {"retried": 0},
        fields | {"terminal_at": None},
        fields | {"position": LAST, "terminal": CURSOR},
        fields | {"terminal_at": target.isoformat()},
    )
    for candidate in cases:
        assert stock_actions._replay_cursor(candidate, frontier, target) is None


async def test_replay_cursor_rejections_keep_the_proven_timestamp_boundary():
    emitted = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=_ulid_millis(CURSOR))
    frontier, target = emitted - timedelta(days=2), emitted + timedelta(seconds=1)
    end = frontier + timedelta(minutes=5)
    accepted = stock_actions._ReplayCursor(CURSOR, emitted, LAST, emitted)
    seek = stock_actions._ReplayCursor(CURSOR, emitted)
    complete = ActionBatch(complete=True, reason="historical_until_close")
    dense = ActionBatch(continuation=CURSOR, continuation_at=emitted, reason="response_limit")
    stalled = await stock_actions._replay_step(
        AsyncMock(return_value=dense), frontier, end, target, frontier, accepted, allow_cursor=True
    )
    assert stalled.cursor == replace(accepted, retried=True) and stalled.batch is None
    stalled_twice = await stock_actions._replay_step(
        AsyncMock(return_value=dense),
        frontier,
        end,
        target,
        frontier,
        stalled.cursor,
        allow_cursor=True,
    )
    assert (
        stalled_twice.cursor is None
        and stalled_twice.frontier == frontier
        and stalled_twice.end == end
    )
    quota = ActionBatch(reason="provider_quota")
    deferred = await stock_actions._replay_step(
        AsyncMock(return_value=quota), frontier, end, target, frontier, accepted, allow_cursor=True
    )
    assert deferred.cursor == accepted and deferred.reason == "provider_quota"
    suspect = ActionBatch(reason="source_gap", uncertain_coin_ids=frozenset({1}))
    requires_review = await stock_actions._replay_step(
        AsyncMock(return_value=suspect),
        frontier,
        end,
        target,
        frontier,
        accepted,
        allow_cursor=True,
    )
    assert requires_review.batch == suspect
    transient = ActionBatch(reason="source_gap")
    retry_search = await stock_actions._replay_step(
        AsyncMock(return_value=transient), frontier, end, target, frontier, seek, allow_cursor=True
    )
    assert retry_search.cursor == replace(seek, retried=True)
    repeated_search = await stock_actions._replay_step(
        AsyncMock(return_value=transient),
        frontier,
        end,
        target,
        frontier,
        retry_search.cursor,
        allow_cursor=True,
    )
    assert repeated_search.cursor is None and repeated_search.frontier == frontier
    forged_terminal = ActionBatch(continuation=CURSOR, continuation_at=emitted, complete=True)
    refused = await stock_actions._replay_step(
        AsyncMock(return_value=forged_terminal),
        frontier,
        end,
        target,
        frontier,
        accepted,
        allow_cursor=True,
    )
    assert refused.batch is None and refused.terminal is None and refused.frontier == frontier

    normal = await stock_actions._replay_step(
        AsyncMock(return_value=dense), frontier, end, target, frontier, None, allow_cursor=False
    )
    assert normal.cursor is None and normal.frontier == frontier and normal.end < end
    search = await stock_actions._replay_step(
        AsyncMock(return_value=complete), frontier, end, target, frontier, seek, allow_cursor=True
    )
    assert search.cursor == replace(seek, search=1) and search.terminal is None
    exhausted = await stock_actions._replay_step(
        AsyncMock(return_value=complete),
        frontier,
        end,
        target,
        frontier,
        search.cursor,
        allow_cursor=True,
    )
    assert (
        exhausted.cursor is None and exhausted.frontier == frontier and exhausted.terminal is None
    )
    closed = await stock_actions._replay_step(
        AsyncMock(return_value=complete), emitted, end, target, emitted, seek, allow_cursor=True
    )
    assert closed.frontier == target and closed.terminal is not None


async def test_dense_recent_window_discovers_terminal_from_accepted_cursor():
    position, at, _ = replay_emission(datetime.now(UTC) - timedelta(minutes=3))
    terminal, terminal_at, _ = replay_emission(at + timedelta(milliseconds=30))
    frontier, target = at - timedelta(seconds=20), at + timedelta(minutes=1)
    cursor = stock_actions._ReplayCursor(position, at)
    discovery = ActionBatch(
        continuation=terminal,
        continuation_at=terminal_at,
        complete=True,
        reason="historical_until_close",
    )
    fetch = AsyncMock(return_value=discovery)

    step = await stock_actions._replay_step(
        fetch, frontier, target, target, frontier, cursor, allow_cursor=True
    )

    fetch.assert_awaited_once_with({"since": at, "until": target})
    assert step.frontier == frontier and step.terminal is None and step.batch is None
    assert step.cursor == replace(cursor, terminal=terminal, terminal_at=terminal_at)


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_unchanged_calendar_renewal_keeps_replay_and_rechecks_snapshot(
    action_scope_monitor, redis_client
):
    factory, settings, origin = action_scope_monitor[:3]
    settings.stock_actions_segment_days = 31
    settings.stock_actions_max_attempts = 2
    catalog = await demand_action_scope(action_scope_monitor, redis_client)

    async def calendar_generation(*, renew: bool = False, new_schedule: bool = False) -> int:
        async with factory.begin() as db:
            calendar = await db.scalar(
                select(StockDataAdmission).where(StockDataAdmission.product == "calendar")
            )
            assert calendar is not None
            if renew:
                calendar.generation += 1
            if new_schedule:
                calendar.calendar = calendar.calendar | {
                    "operator_schedule_generation": calendar.generation
                }
            return calendar.generation

    await calendar_generation(new_schedule=True)
    with respx.mock() as router:
        rest, replay = routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:

            async def collect():
                await redis_client.delete(stock_actions.WINDOW_KEY)
                return await cycle(
                    (factory, settings, origin), redis_client, http, catalog_redis=catalog
                )

            assert (await collect()).status == "source_error"
            assert replay.call_count == 1
            generation = await calendar_generation(renew=True)
            assert (await collect()).status == "source_error"
            assert rest.calls[1].request.url.params["start"] == origin.date().isoformat()
            assert replay.call_count == 1
            assert (await collect()).status == "ok"
            current = await action_scope_state(action_scope_monitor)
            assert (
                current.staged_continuation["last_completed"]["calendar_generation"] == generation
            )
            assert current.covered_until is not None

            await calendar_generation(renew=True)
            assert (await collect()).status == "source_error"
            assert (
                replay.calls.last.request.url.params["since"] == current.covered_until.isoformat()
            )

            await calendar_generation(renew=True, new_schedule=True)
            assert (await collect()).status == "source_error"
            assert replay.calls.last.request.url.params["since"] == origin.isoformat()


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_cycle_timeout_keeps_completed_segment_for_restart(
    action_scope_monitor, redis_client
):
    _, settings, origin = action_scope_monitor[:3]
    settings.stock_actions_segment_days = 31
    settings.stock_actions_cycle_budget_seconds = 4
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    starts = []

    async def respond(request):
        if request.url.host == "stream.data.alpaca.markets":
            return httpx.Response(200, content=b"", headers={"content-type": "text/event-stream"})
        starts.append(request.url.params["start"])
        if len(starts) == 2:
            await asyncio.sleep(8)
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})

    async with httpx.AsyncClient(trust_env=False, transport=httpx.MockTransport(respond)) as http:
        result = await cycle(action_scope_monitor[:3], redis_client, http, catalog_redis=catalog)
        assert result.status == "source_error"
        row = await action_scope_state(action_scope_monitor)
        resumed_from = (origin.date() + timedelta(days=31)).isoformat()
        assert starts == [origin.date().isoformat(), resumed_from]
        assert row.staged_continuation["next_date"] == resumed_from
        assert row.staged_continuation["last_attempt"]["reason"] == "cycle_budget"
        assert row.staged_continuation["replay_terminal"]["reason"] == "historical_until_close"

        await redis_client.delete(stock_actions.WINDOW_KEY)
        result = await cycle(action_scope_monitor[:3], redis_client, http, catalog_redis=catalog)
        assert result.status == "ok" and starts[2] == resumed_from


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_dense_replay_resumes_by_id_and_requires_final_timestamp_eof(
    action_scope_monitor, redis_client, monkeypatch
):
    factory, settings, origin = action_scope_monitor[:3]
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    # Keep both the synthetic journal origin and its separate recent tail in
    # the fixture's short review lifetime.
    monkeypatch.setattr(stock_actions, "REPLAY_ANCHOR_LOOKBACK_HOURS", (1 / 120, 1))
    left_id, _, left = replay_emission(origin + timedelta(seconds=30))
    middle_id, _, middle = replay_emission(origin + timedelta(seconds=60))
    end_id, end_at, end = replay_emission(datetime.now(UTC) - timedelta(seconds=5))
    calls = []
    make_budget = stock_actions._cycle_budget
    run_number = 0

    def budget_for_cycle(settings):
        budget = make_budget(settings)
        budget.max_mutations = 1 if run_number == 1 else 2
        return budget

    monkeypatch.setattr(stock_actions, "_cycle_budget", budget_for_cycle)

    def respond(request):
        if request.url.host != "stream.data.alpaca.markets":
            return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})
        query = dict(request.url.params)
        calls.append(query)
        return httpx.Response(
            200,
            content=(left + middle, end, left + middle + end, middle + end, end)[run_number - 1],
            headers={"Content-Type": "text/event-stream"},
        )

    async with httpx.AsyncClient(trust_env=False, transport=httpx.MockTransport(respond)) as http:
        for run_number in range(1, 6):
            settings.stock_actions_max_attempts = 2 if run_number == 1 else 1
            await redis_client.delete(stock_actions.WINDOW_KEY)
            result = await cycle(
                (factory, settings, origin), redis_client, http, catalog_redis=catalog
            )
            state = await action_scope_state(action_scope_monitor)
            progress = state.staged_continuation
            if run_number < 5:
                assert result.status == "source_error"
                assert state.valid_until is None and state.covered_until is None
                assert progress["replay_terminal"] is None
                assert "last_completed" not in progress
            cursor = progress["replay_cursor"]
            if run_number == 1:
                assert cursor["position"] == left_id and cursor["terminal"] is None
            elif run_number == 2:
                assert cursor["position"] == left_id and cursor["terminal"] == end_id
            elif run_number == 3:
                assert cursor["position"] == middle_id and cursor["terminal"] == end_id
            else:
                assert cursor is None

    assert result.status == "ok" and state.valid_until > datetime.now(UTC)
    assert calls[2] == {"since_id": left_id, "until_id": end_id, "region": "us"}
    assert calls[3] == {"since_id": middle_id, "until_id": end_id, "region": "us"}
    assert calls[4]["since"] == end_at.isoformat() and calls[4]["until"] == calls[0]["until"]
    assert progress["last_completed"]["replay"]["reason"] == "historical_until_close"


def replay_emission(at, wire=None):
    indexes = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    at = at.replace(microsecond=at.microsecond // 1000 * 1000)
    ms = int(at.timestamp() * 1000)
    cursor = "".join(indexes[(ms >> shift) & 31] for shift in range(45, -1, -5)) + "0" * 16
    [event] = json.loads(replay_frame(cursor, symbol="ZZZZ").removeprefix(b"data: "))
    event["at"] = at.isoformat()
    if wire is not None:
        event["ca"] = {**wire, "rate": str(wire["rate"])}
    return cursor, at, b"data: " + json.dumps(event).encode() + b"\n\n"


async def test_featured_resumes_replay_and_checks_terminal_in_one_cycle(
    monitor, redis_client, monkeypatch
):
    factory, settings, origin = monitor[:3]
    first, _, left = replay_emission(origin + timedelta(seconds=30))
    last, at, right = replay_emission(datetime.now(UTC) - timedelta(seconds=3))
    monkeypatch.setattr(stock_actions, "REPLAY_ANCHOR_LOOKBACK_HOURS", (1 / 120, 1))
    options = stock_actions._cycle_budget
    requests = []

    def create_budget(settings):
        budget = options(settings)
        if not requests:
            budget.max_mutations = 1
        return budget

    def respond(request):
        if request.url.host != "stream.data.alpaca.markets":
            return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})
        requests.append(dict(request.url.params))
        content = (left + right, right, left + right, right)[len(requests) - 1]
        return httpx.Response(200, content=content, headers={"Content-Type": "text/event-stream"})

    monkeypatch.setattr(stock_actions, "_cycle_budget", create_budget)
    async with httpx.AsyncClient(trust_env=False, transport=httpx.MockTransport(respond)) as http:
        settings.stock_actions_max_attempts = 2
        assert (
            await cycle((factory, settings, origin), redis_client, http)
        ).status == "source_error"
        await redis_client.delete(stock_actions.WINDOW_KEY)
        settings.stock_actions_max_attempts = 6
        assert (await cycle((factory, settings, origin), redis_client, http)).status == "ok"

    assert requests[2] == {"since_id": first, "until_id": last, "region": "us"}
    assert requests[3]["since"] == at.isoformat()
    assert requests[3]["until"] == requests[0]["until"]


@pytest.mark.parametrize("headroom", ["ready", "calls", "clock", "featured", "mutations", "quota"])
async def test_catalog_extra_replay_checks_new_known_ids_before_publication(
    catalog_monitor, redis_client, monkeypatch, headroom
):
    factory, settings, origin, binding, admission_id = catalog_monitor
    now = datetime.now(UTC)
    await demand_action_scope(catalog_monitor, redis_client)
    wire, review = dividend_wire_facts(
        origin,
        now,
        binding.provider_symbol,
        binding.provider_asset_id,
        binding.listing_exchange,
        catalog=(binding.catalog_id, binding.listing_id),
    )
    async with factory.begin() as db:
        grant = await db.get(StockCatalogAdmission, admission_id)
        grant.scope = {**grant.scope, "dividend_evidence": [review]}
        if headroom == "featured":
            for source in (action_admitted(), admitted("reference")):
                db.add(
                    StockDataAdmission(
                        **asdict(
                            replace(
                                source,
                                reviewed_at=origin,
                                valid_from=origin,
                                valid_until=origin + timedelta(hours=1),
                            )
                        )
                    )
                )

    featured_cycles = []

    async def featured(_db, _redis, _http, _settings, _token, _now, budget):
        featured_cycles.append((budget.attempts, budget.max_attempts, budget.remaining()))
        return stock_actions.CycleResult("ok")

    if headroom == "featured":
        monkeypatch.setattr(stock_actions, "_refresh", featured)

    monkeypatch.setattr(stock_actions, "REPLAY_ANCHOR_LOOKBACK_HOURS", (1 / 120, 1))
    left_id, _, left = replay_emission(origin + timedelta(seconds=30))
    _, _, middle = replay_emission(origin + timedelta(seconds=60), wire)
    end_id, end_at, end = replay_emission(now - timedelta(seconds=5))
    replay_calls, known_ids = [], []
    clock = 0.0
    cycle_number = 1
    make_budget = stock_actions._cycle_budget

    def create_budget(settings):
        budget = make_budget(settings)
        budget.monotonic = lambda: clock
        if cycle_number == 1 or headroom == "mutations":
            budget.max_mutations = 1
        return budget

    monkeypatch.setattr(stock_actions, "_cycle_budget", create_budget)

    def respond(request):
        nonlocal clock
        query = dict(request.url.params)
        if request.url.host == "stream.data.alpaca.markets":
            replay_calls.append(query)
            if cycle_number == 2 and headroom == "clock":
                clock = 17
            if cycle_number == 2 and headroom == "featured":
                clock = 8
            data = (left + middle, end, left + middle + end, end)[len(replay_calls) - 1]
            headers = {"Content-Type": "text/event-stream"}
            if cycle_number == 2 and headroom == "quota":
                headers |= {
                    "x-ratelimit-limit": "5",
                    "x-ratelimit-remaining": "1",
                    "x-ratelimit-reset": str(int(datetime.now(UTC).timestamp()) + 30),
                }
            return httpx.Response(200, content=data, headers=headers)
        found = {}
        if "ids" in query:
            known_ids.append(query["ids"])
            found = {"cash_dividends": [wire]}
        return httpx.Response(200, json={"corporate_actions": found, "next_page_token": None})

    settings.stock_actions_max_attempts = 4 if headroom == "featured" else 2
    async with httpx.AsyncClient(trust_env=False, transport=httpx.MockTransport(respond)) as http:
        assert (
            await cycle((factory, settings, origin), redis_client, http)
        ).status == "source_error"
        staged = (await action_scope_state(catalog_monitor)).staged_continuation
        assert staged["known_sweep"]["high_water"] == 0
        assert staged["replay_cursor"]["position"] == left_id

        cycle_number = 2
        settings.stock_actions_max_attempts = {"calls": 2, "featured": 8}.get(headroom, 4)
        await redis_client.delete(stock_actions.WINDOW_KEY)
        assert (
            await cycle((factory, settings, origin), redis_client, http)
        ).status == "source_error"
        state = await action_scope_state(catalog_monitor)
        assert state.valid_until is None and state.covered_until is None
        if headroom != "ready":
            assert len(replay_calls) == 2 and not known_ids
            if headroom == "featured":
                assert featured_cycles == [(2, 4, 26.0), (1, 8, 18.0)]
            return

        assert replay_calls[2] == {"since_id": left_id, "until_id": end_id, "region": "us"}
        assert known_ids == [wire["id"]]
        assert state.staged_continuation["known_sweep"]["high_water"] > 0

        cycle_number = 3
        await redis_client.delete(stock_actions.WINDOW_KEY)
        assert (await cycle((factory, settings, origin), redis_client, http)).status == "ok"
        state = await action_scope_state(catalog_monitor)
        assert replay_calls[3]["since"] == end_at.isoformat()
        assert (
            state.valid_until > now
            and state.staged_continuation["last_completed"]["known_count"] == 1
        )


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_replay_preserves_interval_when_discovery_exhausts_send_window(
    action_scope_monitor, redis_client, monkeypatch
):
    _, settings, origin = action_scope_monitor[:3]
    settings.stock_actions_segment_days = 100
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    discovery = []
    replay_intervals = []
    seconds = 0.0
    make_budget = stock_actions._cycle_budget
    read_snapshot = stock_actions.fetch_action_snapshot

    def create_budget(settings):
        budget = make_budget(settings)
        if not discovery:
            budget.monotonic = lambda: seconds
        return budget

    async def consume_send_window(http, mappings, evidence, now, budget, **options):
        nonlocal seconds
        batch = await read_snapshot(http, mappings, evidence, now, budget, **options)
        assert batch.complete
        seconds = budget.total_seconds - budget.persistence_reserve_seconds + 0.01
        return batch

    monkeypatch.setattr(stock_actions, "_cycle_budget", create_budget)
    monkeypatch.setattr(stock_actions, "fetch_action_snapshot", consume_send_window)

    def respond(request):
        if request.url.host == "stream.data.alpaca.markets":
            replay_intervals.append((request.url.params["since"], request.url.params["until"]))
            return httpx.Response(200, content=b"", headers={"content-type": "text/event-stream"})
        discovery.append(request.url.params["start"])
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})

    async with httpx.AsyncClient(trust_env=False, transport=httpx.MockTransport(respond)) as http:
        result = await cycle(action_scope_monitor[:3], redis_client, http, catalog_redis=catalog)
        assert result.status == "source_error"
        row = await action_scope_state(action_scope_monitor)
        staged = row.staged_continuation
        assert staged["last_attempt"]["reason"] == "cycle_budget"
        assert staged["replay_end"] == staged["target_until"]
        assert discovery == [origin.date().isoformat()] and not replay_intervals

        await redis_client.delete(stock_actions.WINDOW_KEY)
        result = await cycle(action_scope_monitor[:3], redis_client, http, catalog_redis=catalog)
        assert result.status == "ok"
        assert replay_intervals == [(origin.isoformat(), staged["target_until"])]


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_completed_replay_witness_survives_rest_only_continuation(
    action_scope_monitor, redis_client
):
    factory, settings, origin = action_scope_monitor[:3]
    settings.stock_actions_segment_days = 31
    settings.stock_actions_max_attempts = 2
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    with respx.mock(assert_all_called=False) as router:
        rest, replay = routes(router)
        for _ in range(3):
            await redis_client.delete(stock_actions.WINDOW_KEY)
            async with httpx.AsyncClient(trust_env=False) as http:
                result = await cycle(
                    (factory, settings, origin), redis_client, http, catalog_redis=catalog
                )
            if result.status == "ok":
                break
            row = await action_scope_state(action_scope_monitor)
            assert row.valid_until is None
            assert "last_completed" not in row.staged_continuation
            assert row.staged_continuation["replay_terminal"]["reason"] == "historical_until_close"
        assert result.status == "ok"
        assert rest.call_count == 3 and replay.call_count == 1
        row = await action_scope_state(action_scope_monitor)
        proof = row.staged_continuation["last_completed"]
        assert proof["quiet"] and proof["observations"] == 0
        assert proof["replay"]["end"] == replay.calls.last.request.url.params["until"]
        assert row.valid_until > datetime.now(UTC)


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_known_id_sweep_resumes_frozen_set_after_restart(action_scope_monitor, redis_client):
    factory, settings, origin = action_scope_monitor[:3]
    binding = action_scope_monitor[3] if len(action_scope_monitor) > 3 else None
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    now = datetime.now(UTC)
    symbol = "FQA" if binding else "AAPL"
    original, _ = dividend_wire_facts(origin, now, symbol, "unused", "NASDAQ")
    originals = [original | {"id": str(uuid4())} for _ in range(3)]
    expected_ids = {row["id"] for row in originals}
    known_tokens = []

    def reply(request):
        parameters = request.url.params
        if "ids" not in parameters:
            data, next_page = originals, None
        else:
            assert set(parameters["ids"].split(",")) == expected_ids
            token = parameters.get("page_token")
            known_tokens.append(token)
            match len(known_tokens):
                case 1:
                    data, next_page = originals[:1], "rejected"
                case 2:
                    assert token == "rejected"
                    return httpx.Response(400, json={"message": "Expired page token"})
                case 3:
                    assert token is None
                    data, next_page = originals[:1], "valid"
                case _:
                    assert token == "valid"
                    data, next_page = originals[:2], None
        return httpx.Response(
            200, json={"corporate_actions": {"cash_dividends": data}, "next_page_token": next_page}
        )

    async def missing_count():
        async with factory() as db:
            return len(
                (
                    await db.scalars(
                        select(StockActionObservation.id).where(
                            StockActionObservation.source_kind == "missing_or_uncertain"
                        )
                    )
                ).all()
            )

    fingerprint = None
    with respx.mock(assert_all_called=False) as router:
        routes(router)
        router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=reply)
        for _ in range(6):
            settings.stock_actions_max_attempts = 1
            await redis_client.delete(stock_actions.WINDOW_KEY)
            async with httpx.AsyncClient(trust_env=False) as http:
                result = await cycle(
                    (factory, settings, origin), redis_client, http, catalog_redis=catalog
                )
            assert result.status == "source_error"
            if len(known_tokens) == 4:
                assert await missing_count() == 1
                break
            assert await missing_count() == 0
            row = await action_scope_state(action_scope_monitor)
            if sweep := row.staged_continuation.get("known_sweep"):
                assert sweep["count"] == 3
                fingerprint = fingerprint or sweep["key"]
                assert sweep["key"] == fingerprint
    assert known_tokens == [None, "rejected", None, "valid"]
    async with factory() as db:
        repeated_observations = (
            await db.scalars(
                select(StockActionObservation.id)
                .join(StockActionSource, StockActionSource.id == StockActionObservation.source_id)
                .where(
                    StockActionSource.provider_event_id == originals[0]["id"],
                    StockActionObservation.source_kind == "rest",
                )
            )
        ).all()
    assert len(repeated_observations) == 2  # Discovery and the first accepted known-ID page.


@pytest.mark.parametrize("product", ["actions", "calendar", "reference"])
async def test_revoked_rights_create_no_http_or_monitor_authority(monitor, redis_client, product):
    async with monitor[0].begin() as db:
        await db.execute(
            update(StockDataAdmission)
            .where(StockDataAdmission.product == product)
            .values(collection_allowed=False)
        )
    with respx.mock() as router:
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
        assert not router.calls
    assert not await states(monitor[0])


async def test_disabled_needs_no_datastore_or_provider(monitor, redis_client):
    monitor[1].stock_actions_enabled = False
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await cycle(monitor, redis_client, http)).status == "ok"
    assert not await states(monitor[0])


@pytest.mark.parametrize("key", [stock_actions.LOCK_KEY, stock_actions.WINDOW_KEY])
async def test_duplicate_cycle_and_cadence_are_independently_owned(monitor, redis_client, key):
    await redis_client.set(key, "other", px=60000)
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await cycle(monitor, redis_client, http)).status == "locked"
    assert await redis_client.get(key) == "other"


async def test_shared_account_budget_counts_real_attempts_and_rejects_excess(monitor, redis_client):
    from app.tasks.stock_scheduler import _admissions, reserve_account_attempt

    settings = monitor[1]
    settings.stock_account_requests_per_minute = 2
    async with monitor[0]() as db:
        auth = await _admissions(db)
    assert await reserve_account_attempt(redis_client, settings, auth)
    with respx.mock(assert_all_called=False) as router:
        rest, replay = routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
            assert http.event_hooks["request"] == []
    assert rest.call_count == 1 and replay.call_count == 0
    assert all(row.health == "reconciling" for row in await states(monitor[0]))
    assert not await reserve_account_attempt(redis_client, settings, auth)


async def test_account_budget_is_atomic_across_concurrent_products(monitor, redis_client):
    import asyncio

    from app.tasks.stock_scheduler import _admissions, reserve_account_attempt

    settings = monitor[1]
    settings.stock_account_requests_per_minute = 3
    async with monitor[0]() as db:
        auth = await _admissions(db)
    results = await asyncio.gather(
        *(reserve_account_attempt(redis_client, settings, auth) for _ in range(12))
    )
    assert sum(results) == 3
    settings.stock_data_account = "other-account"
    assert await reserve_account_attempt(redis_client, settings, auth)


@pytest.mark.parametrize("phase", ["acquire", "release"])
async def test_redis_failure_is_bounded_and_sanitized(monitor, redis_client, monkeypatch, phase):
    from redis.exceptions import RedisError

    async def failed(*args, **kwargs):
        raise RedisError("private-credential-never-log")

    monkeypatch.setattr(redis_client, "set" if phase == "acquire" else "eval", failed)
    with respx.mock(assert_all_called=False) as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle(monitor, redis_client, http)
    assert result.status == ("lock_error" if phase == "acquire" else "source_error")


async def test_hung_source_cancels_and_releases_only_own_lease(monitor, redis_client):
    import asyncio

    entered = asyncio.Event()

    async def hang(request):
        entered.set()
        await asyncio.Event().wait()

    with respx.mock(assert_all_called=False) as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=hang)
        async with httpx.AsyncClient(trust_env=False) as http:
            task = asyncio.create_task(cycle(monitor, redis_client, http))
            await asyncio.wait_for(entered.wait(), 3)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert http.event_hooks["request"] == []
    assert not await redis_client.exists(stock_actions.LOCK_KEY)
    assert all(r.health == "reconciling" for r in await states(monitor[0]))


async def test_health_deadline_never_outlives_reviewed_calendar(monitor, redis_client):
    reviewed_until = datetime.now(UTC) + timedelta(seconds=10)
    async with monitor[0].begin() as db:
        row = (
            await db.execute(
                select(StockDataAdmission).where(StockDataAdmission.product == "calendar")
            )
        ).scalar_one()
        row.calendar = {**row.calendar, "review_valid_until": reviewed_until.isoformat()}
    with respx.mock() as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
    assert all(r.valid_until == reviewed_until for r in await states(monitor[0]))


def mixed_body():
    from uuid import UUID

    today = datetime.now(UTC).date()
    base = {
        "symbol": "AAPL",
        "cusip": "037833100",
        "process_date": today.isoformat(),
        "ex_date": (today + timedelta(days=2)).isoformat(),
    }
    return {
        "corporate_actions": {
            "cash_dividends": [
                {
                    **base,
                    "id": str(UUID(int=1)),
                    "rate": 1,
                    "currency": "USD",
                    "foreign": False,
                    "special": False,
                    "record_date": base["ex_date"],
                    "payable_date": (today + timedelta(days=5)).isoformat(),
                }
            ],
            "forward_splits": [{**base, "id": str(UUID(int=2)), "old_rate": 1, "new_rate": 2}],
            "reverse_splits": [{**base, "id": str(UUID(int=3)), "old_rate": 2, "new_rate": 1}],
        },
        "next_page_token": None,
    }


async def test_mixed_events_only_cash_dividends_receive_entitlement_derivation(
    monitor, redis_client
):
    from app.services.corporate_actions import persistent_action_holds

    with respx.mock() as router:
        routes(router, body=mixed_body())
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
    async with monitor[0]() as db:
        event = (await db.execute(select(StockActionEvent).limit(1))).scalar_one()
        assert await persistent_action_holds(db, event.coin_id)
    assert len(await states(monitor[0])) == 20


async def test_retained_old_ids_recheck_and_missing_hold_survives_recovery(monitor, redis_client):
    from app.services.corporate_actions import persistent_action_holds

    original = mixed_body()
    for group in original["corporate_actions"].values():
        for event in group:
            event["process_date"] = monitor[2].date().isoformat()
    phase = 0
    requests = []

    def respond(request):
        requests.append(dict(request.url.params))
        body = (
            original
            if phase == 0 or (phase == 2 and "ids" in request.url.params)
            else {"corporate_actions": {}, "next_page_token": None}
        )
        return httpx.Response(200, json=body)

    with respx.mock(assert_all_called=False) as router:
        routes(router)
        router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=respond)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
            for phase in (1, 2):
                await redis_client.delete(stock_actions.WINDOW_KEY)
                result = await cycle(monitor, redis_client, http)
                assert result.status == ("source_error" if phase == 1 else "ok")
    known_requests = [request for request in requests if "ids" in request]
    assert len(known_requests) == 3
    assert all(set(request) == {"ids", "limit"} for request in known_requests)
    async with monitor[0]() as db:
        cid = (await db.execute(select(StockActionEvent.coin_id).limit(1))).scalar_one()
        assert "source_gap" in await persistent_action_holds(db, cid)
        assert (await db.get(StockActionState, cid)).health == "reconciling"


async def test_eight_attempt_rest_bound_resumes_token_after_process_restart(monitor, redis_client):
    def page(request):
        token = int(request.url.params.get("page_token", "0"))
        return httpx.Response(
            200,
            json={
                "corporate_actions": {},
                "next_page_token": str(token + 1) if token < 8 else None,
            },
        )

    with respx.mock(assert_all_called=False) as router:
        rest = router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=page)
        replay = router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
        rows = await states(monitor[0])
        assert rest.call_count == 8 and replay.call_count == 0
        assert all(r.staged_continuation["continuation"] == "8" for r in rows)
        target = rows[0].staged_continuation["target_until"]
        await redis_client.delete(stock_actions.WINDOW_KEY)
        # New HTTP client and service invocation use SQL-only recovery state.
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"
        assert rest.calls[8].request.url.params["page_token"] == "8"
        assert replay.calls.last.request.url.params["until"] == target
    assert all(r.health == "current" for r in await states(monitor[0]))


@pytest.mark.parametrize("microseconds", [0, 126_962], ids=["instant", "subsecond"])
def test_replay_expands_a_verified_small_window_without_skipping_coverage(microseconds):
    origin = datetime(2026, 12, 1, tzinfo=UTC)
    target = origin + timedelta(days=12, microseconds=1)
    frontier, end = origin, origin + timedelta(microseconds=microseconds)
    batch = ActionBatch(complete=True, reason="historical_until_close")
    for _ in range(45):
        covered, next_end, witness, _ = stock_actions._replay_progress(
            batch, frontier, end, target, origin
        )
        assert covered == end and covered <= next_end <= target
        if witness is not None:
            assert covered == target
            assert witness["start"] == origin.isoformat()
            assert witness["terminal_start"] == frontier.isoformat()
            break
        assert next_end > covered
        frontier, end = covered, next_end
    else:
        pytest.fail("A verified narrow replay must regain useful interval size")


@pytest.mark.parametrize("tail_microseconds", [0, 1], ids=["even-window", "one-microsecond-tail"])
async def test_large_replay_gap_bisects_and_advances_only_completed_frontier(
    monitor, redis_client, monkeypatch, tail_microseconds
):
    monitor[1].stock_actions_max_response_bytes = 1024
    target = monitor[2] + timedelta(days=2, microseconds=tail_microseconds)

    async def clock(_db):
        return target

    monkeypatch.setattr(stock_actions, "_clock", clock)
    intervals = []

    def replay(request):
        start = datetime.fromisoformat(request.url.params["since"])
        end = datetime.fromisoformat(request.url.params["until"])
        intervals.append((start, end))
        body = b":" * 1025 if end - start > timedelta(days=1, seconds=1) else b""
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    with respx.mock(assert_all_called=False) as router:
        rest, _ = routes(router)
        router.get(url__startswith="https://stream.data.alpaca.markets/").mock(side_effect=replay)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
            first = (await states(monitor[0]))[0]
            assert first.staged_continuation["replay_frontier"] == monitor[2].isoformat()
            assert first.covered_until is None
            await redis_client.delete(stock_actions.WINDOW_KEY)
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
            second = (await states(monitor[0]))[0]
            assert second.covered_until is None
            assert second.staged_continuation["replay_frontier"] == intervals[1][1].isoformat()
            await redis_client.delete(stock_actions.WINDOW_KEY)
            result = await cycle(monitor, redis_client, http)
            assert result.status == "ok"
    assert rest.call_count == 1
    assert intervals[0][0] == intervals[1][0] == monitor[2]
    assert intervals[0][1] == intervals[-1][1] == target
    assert [end for _, end in intervals[1:-1]] == [start for start, _ in intervals[2:]]


async def test_unfinishable_same_instant_density_stays_explicitly_held(
    monitor, redis_client, monkeypatch
):
    fixed = datetime.now(UTC)
    monitor[1].stock_actions_coverage_start = fixed - timedelta(microseconds=1)
    monitor[1].stock_actions_max_response_bytes = 1024

    async def clock(db):
        return fixed

    monkeypatch.setattr(stock_actions, "_clock", clock)
    with respx.mock(assert_all_called=False) as router:
        routes(router)
        router.get(url__startswith="https://stream.data.alpaca.markets/").respond(
            200, content=b":" * 1025, headers={"content-type": "text/event-stream"}
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
    rows = await states(monitor[0])
    assert all(r.staged_continuation["reason"] == "replay_density_limit" for r in rows)
    assert all(r.covered_until is None and r.health == "reconciling" for r in rows)


@pytest.mark.parametrize("problem", ["baseline", "future", "mapping", "journal"])
async def test_invalid_baseline_mapping_or_journal(monitor, redis_client, problem):
    factory, settings, baseline = monitor
    if problem == "baseline":
        settings.stock_actions_coverage_start = None
    elif problem == "future":
        settings.stock_actions_coverage_start = datetime.now(UTC) + timedelta(days=1)
    else:
        async with factory.begin() as db:
            if problem == "mapping":
                await db.execute(update(StockInstrument).values(provider_verified_at=None))
            else:
                cid = (await db.execute(select(StockInstrument.coin_id).limit(1))).scalar_one()
                db.add(StockActionState(coin_id=cid, admission_generation=4))
    with respx.mock() as router:
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
        assert not router.calls


@pytest.mark.parametrize("problem", ["permission", "lease"])
async def test_post_await_authority_or_lease_loss(monitor, redis_client, problem):
    async def response(request):
        if problem == "permission":
            async with monitor[0].begin() as db:
                await db.execute(
                    update(StockDataAdmission)
                    .where(StockDataAdmission.product == "actions")
                    .values(derived_allowed=False)
                )
        else:
            await redis_client.set(stock_actions.LOCK_KEY, "new-owner", px=60000)
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})

    with respx.mock(assert_all_called=False) as router:
        router.get("https://data.alpaca.markets/v1/corporate-actions").mock(side_effect=response)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
    assert all(
        r.health == "reconciling" and r.valid_until is None for r in await states(monitor[0])
    )
    if problem == "lease":
        assert await redis_client.get(stock_actions.LOCK_KEY) == "new-owner"


@pytest.mark.parametrize(
    "race", ["epoch", "delete", "covered", "permission", "expired", "stale_window"]
)
async def test_global_publication_race_rolls_back_all_twenty(
    monitor, redis_client, monkeypatch, race
):
    original = AsyncSession.execute
    clock = stock_actions._clock
    raced = False

    async def execute(db, statement, *args, **kwargs):
        nonlocal raced
        if (
            not raced
            and getattr(statement, "_for_update_arg", None) is not None
            and "stock_gate" not in db.info
            and "stock_action_state" in str(statement)
        ):
            raced = True
            async with monitor[0].begin() as other:
                cid = (
                    await other.execute(
                        select(StockActionState.coin_id).order_by(StockActionState.coin_id).limit(1)
                    )
                ).scalar_one()
                if race == "delete":
                    await other.execute(
                        delete(StockActionState).where(StockActionState.coin_id == cid)
                    )
                elif race == "permission":
                    await other.execute(
                        update(StockDataAdmission)
                        .where(StockDataAdmission.product == "actions")
                        .values(collection_allowed=False)
                    )
                elif race not in ("expired", "stale_window"):
                    await other.execute(
                        update(StockActionState)
                        .where(StockActionState.coin_id == cid)
                        .values(
                            **(
                                {"epoch": StockActionState.epoch + 1}
                                if race == "epoch"
                                else {"covered_until": monitor[2]}
                            )
                        )
                    )
        return await original(db, statement, *args, **kwargs)

    async def checked_clock(db):
        value = await clock(db)
        if raced and "stock_gate" not in db.info:
            if race == "expired":
                return value + timedelta(days=1)
            if race == "stale_window":
                return value + timedelta(minutes=3)
        return value

    monkeypatch.setattr(AsyncSession, "execute", execute)
    monkeypatch.setattr(stock_actions, "_clock", checked_clock)
    with respx.mock() as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
    assert raced
    rows = await states(monitor[0])
    assert all(r.health == "reconciling" and r.valid_until is None for r in rows)
    if race == "stale_window":
        assert all(
            r.covered_until is not None and r.staged_continuation["target_until"] is None
            for r in rows
        )


@pytest.mark.parametrize("overflow", ["known", "entitlements"])
async def test_event_capacity_refuses_without_silent_truncation(monitor, redis_client, overflow):
    from uuid import uuid4

    factory = monitor[0]
    async with factory.begin() as db:
        cid = (await db.execute(select(StockInstrument.coin_id).limit(1))).scalar_one()
        for _ in range(1001):
            event = StockActionEvent(
                coin_id=cid, economic_key=str(uuid4()), first_observed_at=datetime.now(UTC)
            )
            db.add(event)
            await db.flush()
            source = StockActionSource(
                event_id=event.id,
                provider="alpaca" if overflow == "known" else "synthetic",
                product="actions",
                provider_event_id=str(uuid4()),
            )
            db.add(source)
            await db.flush()
            if overflow == "entitlements":
                revision = StockActionRevision(
                    event_id=event.id,
                    source_id=source.id,
                    ordinal=1,
                    fingerprint="a" * 64,
                    mutation_kind="snapshot",
                    observed_at=datetime.now(UTC),
                    admission_generation=4,
                    normalized_terms={"event_type": "cash_dividend"},
                    classification="supported_dividend",
                    reason="synthetic capacity proof",
                )
                db.add(revision)
                await db.flush()
                event.current_revision_id = revision.id
    with respx.mock(assert_all_called=False) as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "source_error"
