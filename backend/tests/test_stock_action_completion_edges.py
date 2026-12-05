"""Exercise durable action proofs with synthetic provider responses."""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core.config import SchedulerSettings
from app.models.corporate_action import StockActionSource, StockActionState
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog import StockCatalogAdmission
from app.models.stock_catalog_finance import StockCatalogActionCoverage
from app.services.alpaca_actions import ActionBudget, ActionError
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.stock_quote_rules import CURATED_SYMBOLS
from app.tasks import stock_actions
from tests.test_stock_action_monitoring import (
    action_scope_monitor as action_scope_monitor,
)
from tests.test_stock_action_monitoring import catalog_monitor as catalog_monitor
from tests.test_stock_action_monitoring import clean_account_attempts as clean_account_attempts
from tests.test_stock_action_monitoring import (
    cycle,
    demand_action_scope,
    dividend_wire_facts,
    routes,
)
from tests.test_stock_action_monitoring import finance_0025 as finance_0025
from tests.test_stock_action_monitoring import finance_0026 as finance_0026
from tests.test_stock_action_monitoring import monitor as monitor
from tests.test_stock_admission import action_admitted, admitted


async def test_known_sweep_refuses_changed_saved_membership(monitor):
    factory, _, origin = monitor
    async with factory() as db:
        coin_ids = list(await db.scalars(select(StockInstrument.coin_id)))
        sweep = await stock_actions._load_known_sweep(db, coin_ids, "policy", origin, None)
        saved = sweep.as_progress()
        assert await stock_actions._load_known_sweep(db, coin_ids, "policy", origin, saved) == sweep

        for changed in (
            {"high_water": -1},
            {"key": "different-window"},
            {"missing": [sweep.high_water + 1]},
        ):
            with pytest.raises(ActionError, match="^known_membership_changed$"):
                await stock_actions._load_known_sweep(
                    db, coin_ids, "policy", origin, saved | changed
                )


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
@pytest.mark.parametrize("invalid_proof", ["terminal-time", "known-membership"])
async def test_incomplete_coverage_replays_after_saved_proof_is_refused(
    action_scope_monitor, redis_client, invalid_proof
):
    factory, settings, origin = action_scope_monitor[:3]
    settings.stock_actions_segment_days = 31
    settings.stock_actions_max_attempts = 2
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    state_query = select(StockActionState)
    if catalog is not None:
        state_query = state_query.where(StockActionState.coin_id == action_scope_monitor[3].coin_id)

    with respx.mock(assert_all_called=False) as router:
        rest, replay = routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (
                await cycle((factory, settings, origin), redis_client, http, catalog_redis=catalog)
            ).status == "source_error"
            async with factory.begin() as db:
                rows = (await db.scalars(state_query)).all()
                assert rows
                coin_ids = [row.coin_id for row in rows]
                staged = rows[0].staged_continuation
                assert staged["replay_terminal"]["reason"] == "historical_until_close"
                target = datetime.fromisoformat(staged["target_until"])
                if invalid_proof == "terminal-time":
                    update = {
                        "replay_terminal": staged["replay_terminal"]
                        | {"terminal_start": "invalid-date"}
                    }
                else:
                    sweep = await stock_actions._load_known_sweep(
                        db, coin_ids, staged["policy_key"], target, None
                    )
                    update = {
                        "known_sweep": sweep.as_progress() | {"missing": [sweep.high_water + 1]}
                    }
                for row in rows:
                    assert row.valid_until is None
                    row.staged_continuation = row.staged_continuation | update

            for _ in range(3):
                await redis_client.delete(stock_actions.WINDOW_KEY)
                if (
                    await cycle(
                        (factory, settings, origin), redis_client, http, catalog_redis=catalog
                    )
                ).status == "ok":
                    break
                async with factory() as db:
                    rows = (await db.scalars(state_query)).all()
                    assert all(row.valid_until is None for row in rows)
                    assert all("last_completed" not in row.staged_continuation for row in rows)
            else:
                pytest.fail("re-supplied source proof failed to publish coverage")

        assert rest.call_count == 3
        assert replay.call_count == 2
        assert [call.request.url.params["since"] for call in replay.calls] == [
            origin.isoformat()
        ] * 2
        assert {call.request.url.params["until"] for call in replay.calls} == {target.isoformat()}
        async with factory() as db:
            rows = (await db.scalars(state_query)).all()
            assert all(row.covered_until == target and row.valid_until > target for row in rows)


def test_current_provider_quota_can_only_lower_the_account_cap():
    now = datetime(2026, 12, 4, 12, tzinfo=UTC)
    budget = ActionBudget()
    reset = now + timedelta(seconds=30)
    budget.observe_quota(
        httpx.Headers(
            {
                "x-ratelimit-limit": "5",
                "x-ratelimit-remaining": "3",
                "x-ratelimit-reset": str(int(reset.timestamp())),
            }
        ),
        now,
    )
    assert stock_actions._reserve_cap(budget, now) == 5
    assert stock_actions._reserve_cap(budget, now, cap=8) == 5
    assert stock_actions._reserve_cap(budget, now, cap=3) == 3
    assert stock_actions._reserve_cap(budget, reset, cap=8) == 8


@pytest.mark.parametrize(
    ("settings_updates", "source_only", "cohorts"),
    [
        ({"env": "prod"}, True, None),
        ({"stock_dividend_posting_enabled": True}, True, None),
        ({}, False, frozenset({"featured"})),
        ({}, True, frozenset()),
        ({}, True, frozenset({"other"})),
    ],
)
async def test_invalid_qualification_configuration_refuses_before_leases(
    settings_updates, source_only, cohorts
):
    settings = SchedulerSettings(
        env="test",
        database_url="postgresql+asyncpg://127.0.0.1/birja_test",
        alpaca_api_key="synthetic",
        alpaca_secret_key="synthetic",
        stock_actions_enabled=True,
        stock_actions_coverage_start=datetime(2026, 12, 4, tzinfo=UTC),
    ).model_copy(update=settings_updates)
    redis, sessionmaker, http = AsyncMock(), Mock(), Mock()
    result = await stock_actions.run_stock_action_cycle(
        sessionmaker=sessionmaker,
        redis=redis,
        http=http,
        settings=settings,
        source_only=source_only,
        qualification_cohorts=cohorts,
    )
    assert result.status == "source_error"
    redis.set.assert_not_awaited()
    sessionmaker.assert_not_called()
    assert http.mock_calls == []


async def test_one_attempt_alternates_only_the_approved_cohorts(catalog_monitor, redis_client):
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
        for instrument in await db.scalars(select(StockInstrument)):
            if instrument.coin_id != binding.coin_id:
                instrument.provider_asset_id = f"synthetic-{instrument.coin_id}"
                instrument.provider_verified_at = origin

    settings.stock_actions_max_attempts = 1
    requests = []

    def respond(request):
        requests.append((request.url.host, frozenset(request.url.params["symbols"].split(","))))
        return httpx.Response(200, json={"corporate_actions": {}, "next_page_token": None})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as http:

        async def qualify(cohorts):
            await redis_client.delete(stock_actions.WINDOW_KEY)
            return await stock_actions.run_stock_action_cycle(
                sessionmaker=factory,
                redis=redis_client,
                catalog_redis=redis_client,
                http=http,
                settings=settings,
                source_only=True,
                qualification_cohorts=frozenset(cohorts),
            )

        try:
            await redis_client.delete(stock_actions.NEXT_COHORT_KEY)
            assert (await qualify({"catalog"})).status == "source_error"
            assert requests == []
            await demand_action_scope(catalog_monitor, redis_client)
            assert (await qualify({"featured", "catalog"})).status == "source_error"
            assert (await qualify({"featured", "catalog"})).status == "source_error"
        finally:
            await redis_client.delete(stock_actions.NEXT_COHORT_KEY)

    assert requests == [
        ("data.alpaca.markets", frozenset({binding.provider_symbol})),
        ("data.alpaca.markets", CURATED_SYMBOLS),
    ]


async def test_catalog_never_publishes_a_different_sweep_readback(
    catalog_monitor, redis_client, monkeypatch, caplog
):
    factory, settings, origin, binding, _ = catalog_monitor
    await demand_action_scope(catalog_monitor, redis_client)
    load_sweep = stock_actions._load_known_sweep

    async def read_then_disagree(db, coin_ids, policy_key, target, saved):
        sweep = await load_sweep(db, coin_ids, policy_key, target, saved)
        return replace(sweep, stalled=True) if saved is not None else sweep

    monkeypatch.setattr(stock_actions, "_load_known_sweep", read_then_disagree)
    with respx.mock() as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            result = await cycle(
                (factory, settings, origin), redis_client, http, catalog_redis=redis_client
            )
    assert result.status == "source_error"
    assert "publication_changed" in caplog.text
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        assert state.health == "reconciling" and state.valid_until is None


@pytest.mark.parametrize("action_scope_monitor", ["monitor", "catalog_monitor"], indirect=True)
async def test_epoch_change_discards_reviewed_observations_before_staging(
    action_scope_monitor, redis_client, caplog
):
    factory, settings, origin = action_scope_monitor[:3]
    catalog = await demand_action_scope(action_scope_monitor, redis_client)
    now = datetime.now(UTC)
    async with factory.begin() as db:
        if catalog is None:
            featured = next(
                row for row in await stock_actions.load_stock_catalog(db) if row.symbol == "AAPL"
            )
            coin_id = featured.coin_id
            wire, reviewed = dividend_wire_facts(
                origin, now, featured.symbol, featured.provider_asset_id, featured.listing_exchange
            )
            admission = await db.scalar(
                select(StockDataAdmission).where(StockDataAdmission.product == "actions")
            )
            admission.allowed_fields = sorted(
                set(admission.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS
            )
        else:
            binding, admission_id = action_scope_monitor[3:]
            coin_id = binding.coin_id
            wire, reviewed = dividend_wire_facts(
                origin,
                now,
                binding.provider_symbol,
                binding.provider_asset_id,
                binding.listing_exchange,
                catalog=(binding.catalog_id, binding.listing_id),
            )
            admission = await db.get(StockCatalogAdmission, admission_id)
        admission.scope = admission.scope | {"dividend_evidence": [reviewed]}

    async def response(request):
        assert "ids" not in request.url.params
        async with factory.begin() as db:
            state = await db.get(StockActionState, coin_id)
            state.epoch += 1
        return httpx.Response(
            200,
            json={
                "corporate_actions": {"cash_dividends": [wire]},
                "next_page_token": None,
            },
        )

    with respx.mock() as router:
        rest, replay = routes(router)
        rest.mock(side_effect=response)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (
                await cycle((factory, settings, origin), redis_client, http, catalog_redis=catalog)
            ).status == "source_error"
    assert rest.call_count == replay.call_count == 1
    assert "publication_changed" in caplog.text
    async with factory() as db:
        state = await db.get(StockActionState, coin_id)
        assert state.valid_until is state.covered_until is None
        assert (
            await db.scalar(
                select(StockActionSource.id).where(
                    StockActionSource.provider_event_id == wire["id"]
                )
            )
            is None
        )


async def test_catalog_rest_refusal_withholds_coverage_and_retains_interval(
    catalog_monitor, redis_client
):
    factory, settings, origin, binding, _ = catalog_monitor
    catalog = await demand_action_scope(catalog_monitor, redis_client)
    with respx.mock(assert_all_called=False) as router:
        rest, replay = routes(router, rest_status=403)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (
                await cycle((factory, settings, origin), redis_client, http, catalog_redis=catalog)
            ).status == "source_error"

    assert rest.call_count == 1 and not replay.called
    async with factory() as db:
        state = await db.get(StockActionState, binding.coin_id)
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        assert state.health == "reconciling"
        assert state.valid_until is coverage.valid_until is None
        assert state.covered_until is coverage.covered_until is None
        assert state.staged_continuation["reason"] == "identity_or_known_id_gap"
        assert state.staged_continuation["next_date"] == origin.date().isoformat()
