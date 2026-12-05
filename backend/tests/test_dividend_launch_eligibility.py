"""Verify the launch handoff in disposable PostgreSQL with synthetic quotes."""

import asyncio
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.corporate_action import StockActionEvent, StockActionState
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog import StockCatalogAdmission
from app.services import corporate_actions as actions
from app.services import stock_sessions
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.stock_catalog_actions import load_catalog_action_authority
from app.services.stock_ownership import StockMovementInput, append_stock_movement
from app.tasks.dividends import run_dividend_cycle
from app.tasks.stock_actions import run_stock_action_cycle
from tests.dividend_fixtures import scheduler
from tests.portfolio_fixtures import economic_snapshot
from tests.stock_action_fixtures import synthetic_fill, synthetic_opening
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_stock_action_monitoring import catalog_monitor as catalog_monitor
from tests.test_stock_action_monitoring import dividend_wire_facts
from tests.test_stock_action_monitoring import finance_0025 as finance_0025
from tests.test_stock_action_monitoring import finance_0026 as finance_0026
from tests.test_stock_admission import action_admitted, admitted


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


async def _sell_book(factory, coin_id, owner, cutoff):
    async with factory.begin() as db:
        fill = await synthetic_fill(
            db, coin_id, owner, side="sell", created_at=cutoff + timedelta(seconds=1)
        )
        await append_stock_movement(
            db,
            StockMovementInput(
                owner,
                coin_id,
                Decimal(-2),
                Decimal(0),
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
    assert settings.stock_actions_segment_days == 100
    assert not settings.stock_dividend_posting_enabled
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as http:
        result = await run_stock_action_cycle(
            sessionmaker=factory, redis=redis_client, http=http, settings=settings, source_only=True
        )
    assert result.status == "ok"
    assert await _books(factory) == before
    if historical:
        await _sell_book(factory, featured, owner, cutoff)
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
                (retained,) = await actions.derive_dividend_entitlements(
                    db, event.id, catalog=catalog
                )
                assert retained.eligible_quantity == 2
            before_launch = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=day + timedelta(days=1)
            )
            selected = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=settings.stock_dividend_launch_date
            )
            after_launch = await actions.dividend_launch_eligibility(
                db, event.id, catalog=catalog, launch_date=day - timedelta(days=1)
            )
            if historical:
                assert before_launch.status == "launch_excluded" and not before_launch.candidates
                assert selected.status == "verified" and selected.candidates == (retained,)
                assert selected.proof is not None and selected.proof.observation_id > 0
                assert selected.proof.cutoff.cutoff == cutoff
                assert after_launch == selected
            else:
                assert selected.status == before_launch.status == after_launch.status == "forecast"
                assert not selected.candidates
    assert (await run_dividend_cycle(sessionmaker=factory, settings=settings)).accepted == 0
    assert await _books(factory) == before
