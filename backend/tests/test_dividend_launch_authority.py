"""Check launch-bound cash authority on disposable PostgreSQL."""

import asyncio
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.corporate_action import StockActionEvent, StockActionRevision
from app.models.stock import StockDataAdmission, StockInstrument, StockSession
from app.models.stock_catalog import StockCatalogAdmission
from app.services import corporate_actions, stock_sessions
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.dividends import process_dividend
from app.services.stock_catalog_actions import load_catalog_action_authority
from app.tasks.dividends import DividendCursor, run_dividend_cycle
from app.tasks.scheduler import CycleResult
from app.tasks.stock_actions import WINDOW_KEY, run_stock_action_cycle
from tests.dividend_fixtures import bind_synthetic_launch, configured_posting, scheduler
from tests.test_dividend_launch_eligibility import _open_book
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_portfolio_dividend_authority import apply, balances
from tests.test_portfolio_dividend_authority import (
    dividend_portfolio_case as dividend_portfolio_case,
)
from tests.test_stock_action_monitoring import catalog_monitor as catalog_monitor
from tests.test_stock_action_monitoring import dividend_due_session_open, dividend_wire_facts
from tests.test_stock_action_monitoring import finance_0025 as finance_0025
from tests.test_stock_action_monitoring import finance_0026 as finance_0026
from tests.test_stock_admission import action_admitted, admitted
from tests.test_stock_catalog_event_history import assert_posted_catalog_dividend


def test_due_session_open_follows_the_new_york_payable_day_after_utc_midnight():
    now = datetime(2026, 12, 9, 0, 15, tzinfo=UTC)
    assert dividend_due_session_open(now) == datetime(2026, 12, 8, 23, 59, 59, 999999, tzinfo=UTC)


@pytest.mark.parametrize("dividend_portfolio_case", ["unbound"], indirect=True)
async def test_prelaunch_payable_leaves_active_portfolio_unchanged(dividend_portfolio_case):
    conn, targets = dividend_portfolio_case
    await conn.execute(
        text("""
            INSERT INTO public.stock_dividend_launch_policy(singleton,launch_date,bound_at)
            SELECT true, (n.at AT TIME ZONE 'America/New_York')::date, n.at
            FROM (SELECT clock_timestamp() AS at) n
        """)
    )
    with pytest.raises(DBAPIError, match="dividend target unverified or not due"):
        await apply(conn, targets[0])
    assert await balances(conn, targets) == [Decimal(100)] * 3
    assert await conn.scalar(text("SELECT count(*) FROM public.stock_dividend_payments")) == 0


async def test_missing_completed_window_refuses_current_review(dividend_portfolio_case):
    conn, targets = dividend_portfolio_case
    await conn.execute(
        text("""
            UPDATE stock_action_state SET staged_continuation=staged_continuation-'last_completed'
            WHERE coin_id=:coin_id
        """),
        targets[0],
    )
    with pytest.raises(DBAPIError, match="dividend completion is unavailable"):
        await apply(conn, targets[0])
    assert await balances(conn, targets) == [Decimal(100)] * 3


@pytest.mark.parametrize("catalog_monitor", ["payable_dividend"], indirect=True)
async def test_two_cohorts_credit_once_after_exact_observation_renewal(
    catalog_monitor, redis_client, engine, monkeypatch
):
    _, settings, origin, binding, catalog_grant_id = catalog_monitor
    await asyncio.to_thread(run_test_migration, "head")
    await install_current_test_grants()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    cutoff = dividend_due_session_open(now)
    day = cutoff.date()
    calendar_bounds = stock_sessions._calendar_bounds

    def bounds(exchange, start, end):
        rows = calendar_bounds(exchange, start, end)
        if not start <= day <= end:
            return rows
        return tuple(
            sorted(
                [
                    *(row for row in rows if row[0] != day),
                    (day, cutoff, cutoff + timedelta(hours=4)),
                ]
            )
        )

    monkeypatch.setattr(stock_sessions, "_calendar_bounds", bounds)
    dates = {key: day.isoformat() for key in ("ex_date", "record_date", "payable_date")}
    durable = {
        "durable_accounting": True,
        "backup_restore": True,
        "retention_mode": "durable-accounting",
    }
    async with factory.begin() as db:
        await bind_synthetic_launch(db, day)
        for instrument in (await db.scalars(select(StockInstrument))).all():
            if instrument.coin_id != binding.coin_id:
                instrument.provider_asset_id = f"synthetic-{instrument.coin_id}"
                instrument.provider_verified_at = origin
        featured = await db.scalar(text("SELECT id FROM coins WHERE symbol='AAPL'"))
        wire, featured_review = dividend_wire_facts(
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
        featured_grant = action_admitted()
        for current in (
            replace(
                featured_grant,
                scope=featured_grant.scope | {"dividend_evidence": [featured_review | dates]},
                allowed_fields=sorted(
                    set(featured_grant.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS
                ),
            ),
            replace(admitted("reference"), scope=admitted("reference").scope | durable),
        ):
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
        catalog_grant = await db.get(StockCatalogAdmission, catalog_grant_id)
        catalog_grant.scope = catalog_grant.scope | {"dividend_evidence": [catalog_review | dates]}
        calendar = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "calendar")
        )
        calendar.scope = calendar.scope | durable
        db.add(
            StockSession(
                exchange="NASDAQ",
                session_date=day,
                opens_at=cutoff,
                closes_at=cutoff + timedelta(hours=4),
                calendar_admission_generation=calendar.generation,
                coverage_start=day,
                coverage_end=day,
            )
        )
        owner = await db.scalar(
            text("INSERT INTO users(email) VALUES ('phase27-source@example.test') RETURNING id")
        )
        await db.execute(text("SELECT initialize_portfolio(:owner)"), {"owner": owner})
    for coin in (featured, binding.coin_id):
        await _open_book(factory, coin, owner, origin)

    rows = (wire | dates, catalog_wire | dates)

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

    async def collect():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond), trust_env=False
        ) as http:
            result = await run_stock_action_cycle(
                sessionmaker=factory,
                redis=redis_client,
                http=http,
                settings=settings,
                source_only=True,
            )
        assert result.status == "ok"

    await collect()
    work = []
    for coin in (featured, binding.coin_id):
        async with scheduler(factory) as db, db.begin():
            event = await db.scalar(
                select(StockActionEvent).where(StockActionEvent.coin_id == coin)
            )
            revision = await db.get(StockActionRevision, event.current_revision_id)
            catalog = (
                await load_catalog_action_authority(
                    db, coin, datetime.now(UTC), account="birja", server="birja", allow_fixture=True
                )
                if coin == binding.coin_id
                else None
            )
            (snapshot,) = await corporate_actions.derive_dividend_entitlements(
                db, event.id, catalog=catalog
            )
            assert snapshot.state == "eligible"
            work.append(
                (
                    coin,
                    revision.admission_generation,
                    dict(
                        portfolio_id=snapshot.portfolio_id,
                        event_id=event.id,
                        entitlement_id=snapshot.id,
                        expected_revision_fingerprint=revision.fingerprint,
                        expected_entitlement_fingerprint=snapshot.fingerprint,
                    ),
                )
            )
    async with factory.begin() as db:
        renewal = await db.scalar(text("SELECT clock_timestamp()"))
        feature = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "actions")
        )
        feature.generation += 1
        feature.reviewed_at = renewal
        feature.scope = feature.scope | {
            "dividend_evidence": [
                featured_review | dates | {"evidence_ref": "synthetic-featured-renewal"}
            ]
        }
        prior = await db.get(StockCatalogAdmission, catalog_grant_id)
        prior.revoked_at = renewal
        db.add(
            StockCatalogAdmission(
                artifact=prior.artifact,
                reference="Fixture catalog renewal",
                is_fixture=prior.is_fixture,
                reviewed_at=renewal,
                valid_until=prior.valid_until,
                fields=prior.fields,
                scope=prior.scope
                | {
                    "dividend_evidence": [
                        catalog_review | dates | {"evidence_ref": "synthetic-catalog-renewal"}
                    ]
                },
            )
        )
    configured = configured_posting(day)
    # The last completed sweep cannot authorize either eligible row after renewal.
    cursor = DividendCursor()
    stale = await run_dividend_cycle(
        sessionmaker=lambda: scheduler(factory), settings=configured, cursor=cursor
    )
    assert stale == CycleResult("ok", rejected=2)
    # Start the next window immediately in this disposable Redis instance.
    await redis_client.delete(WINDOW_KEY)
    await collect()
    for selected_cursor in (cursor, DividendCursor()):
        result = await run_dividend_cycle(
            sessionmaker=lambda: scheduler(factory), settings=configured, cursor=selected_cursor
        )
        assert result == CycleResult("ok", accepted=2)
    for coin, old_generation, args in work:
        async with scheduler(factory) as db:
            observed = await db.scalar(
                text("SELECT admission_generation FROM stock_action_state WHERE coin_id=:coin"),
                {"coin": coin},
            )
        assert observed != old_generation
        async with engine.begin() as conn:
            recorded = await apply(
                conn,
                {
                    **args,
                    "revision_fingerprint": args["expected_revision_fingerprint"],
                    "entitlement_fingerprint": args["expected_entitlement_fingerprint"],
                },
            )
        async with scheduler(factory) as db:
            receipt = await process_dividend(db, **args)
            assert receipt.outcome == "original"
            assert receipt.payment_id == recorded["payment_id"]
            assert await process_dividend(db, **args) == receipt
    async with factory() as db:
        assert await db.scalar(
            text("SELECT cash FROM accounts WHERE user_id=:owner"), {"owner": owner}
        ) == Decimal("10001.00")
        assert await db.scalar(text("SELECT count(*) FROM stock_action_revisions")) == 2
        assert await db.scalar(text("SELECT count(*) FROM stock_dividend_payments")) == 2
        root = await db.scalar(
            text("SELECT id FROM accounts WHERE user_id=:owner"), {"owner": owner}
        )
    await assert_posted_catalog_dividend(engine, binding, owner, root, cutoff, day)
