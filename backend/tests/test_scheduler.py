import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import SchedulerSettings
from app.models.price import Coin, Price
from app.services.kraken import TICKER_URL, KrakenError
from app.services.price_rules import Candidate
from app.services.prices import AcceptedPrice, load_active_coins, upsert_prices
from app.tasks import scheduler
from app.tasks.scheduler import LOCK_KEY, CycleResult, build_source, run_cycle

FIXTURE = Path(__file__).parent / "fixtures" / "kraken_ticker_ok.json"
NOW = datetime(2026, 10, 28, 12, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "quotes,actions_enabled,posting_enabled,raises",
    [
        (False, False, False, False),
        (False, True, False, False),
        (True, False, False, False),
        (True, True, True, False),
        (True, True, True, True),
    ],
)
async def test_independent_stock_loops(
    monkeypatch, quotes, actions_enabled, posting_enabled, raises
):
    settings = SchedulerSettings(
        env="test",
        database_url="postgresql+asyncpg://birja_test:test@127.0.0.1:55432/birja_test",
        redis_url="redis://:test@127.0.0.1:56379/0",
        stock_actions_enabled=actions_enabled,
        stock_dividend_posting_enabled=posting_enabled,
        stock_dividend_launch_date=date(2026, 11, 1),
        stock_data_enabled=quotes,
        stock_actions_coverage_start=datetime(2026, 11, 1, tzinfo=UTC),
        alpaca_api_key="synthetic-key",
        alpaca_secret_key="synthetic-secret",
    )
    monkeypatch.setattr(scheduler, "get_scheduler_settings", lambda: settings)
    seen = []
    stop = asyncio.Event()
    posting = actions_enabled and posting_enabled

    async def run_loop(*, cycle, interval, stop, heartbeat=scheduler.HEARTBEAT_PATH):
        # Include the action loop, which polls for an eligible collection
        # window independently of the scheduler health heartbeat.
        if cycle.__name__ == "action_cycle":
            assert heartbeat is None
            assert interval == scheduler.ACTION_WINDOW_CHECK_SECONDS
        elif heartbeat is None:
            return
        result = await cycle()
        seen.append(result.accepted)
        if len(seen) == 1 + int(quotes) + int(actions_enabled) + int(posting):
            stop.set()

    async def crypto(**kwargs):
        return CycleResult("ok", accepted=15)

    async def actions(**kwargs):
        assert kwargs["http"].trust_env is False
        assert kwargs["http"].headers["APCA-API-KEY-ID"] == "synthetic-key"
        if raises:
            raise ValueError("private-provider-payload")
        return CycleResult("ok", accepted=20)

    async def quote_cycle(**kwargs):
        assert kwargs["http"].headers["APCA-API-KEY-ID"] == "synthetic-key"
        if raises:
            raise ValueError("private-provider-payload")
        return CycleResult("ok", accepted=30)

    async def dividend_cycle(**kwargs):
        assert "http" not in kwargs and "redis" not in kwargs
        if raises:
            raise ValueError("private-dividend-payload")
        return CycleResult("ok", accepted=40)

    from app.tasks import dividends, stock_actions, stock_scheduler

    monkeypatch.setattr(stock_actions, "run_stock_action_cycle", actions)
    monkeypatch.setattr(stock_scheduler, "run_stock_cycle", quote_cycle)
    monkeypatch.setattr(dividends, "run_dividend_cycle", dividend_cycle)
    monkeypatch.setattr(scheduler, "run", run_loop)
    monkeypatch.setattr(scheduler, "run_cycle", crypto)
    await scheduler.amain(stop)
    expected = (
        [15]
        + ([0 if raises else 20] if actions_enabled else [])
        + ([0 if raises else 40] if posting else [])
        + ([0 if raises else 30] if quotes else [])
    )
    assert sorted(seen) == sorted(expected)


async def test_personal_stock_loops_pause_when_another_address_is_listed(monkeypatch, tmp_path):
    owner = "test-owner@example.com"
    email_file = tmp_path / "allowed-emails.txt"
    await asyncio.to_thread(email_file.write_text, f"{owner}\nguest@example.com\n")
    settings = SchedulerSettings(
        stock_data_enabled=True,
        stock_actions_enabled=True,
        stock_dividend_posting_enabled=True,
        stock_dividend_launch_date=date(2026, 11, 1),
        stock_actions_coverage_start=datetime(2026, 11, 1, tzinfo=UTC),
        alpaca_api_key="synthetic-key",
        alpaca_secret_key="synthetic-secret",
        stock_data_owner_id=1,
        stock_data_owner_email=owner,
        auth_allowed_emails_file=str(email_file),
    )
    observed: dict[str, CycleResult] = {}

    async def run_loop(*, cycle, **kwargs):
        if cycle.__name__ != "halt_cycle":
            observed[cycle.__name__] = await cycle()

    async def crypto(**kwargs):
        return CycleResult("ok", accepted=1)

    async def unexpected(**kwargs):
        pytest.fail("The personal source was used for a widened audience")

    from app.tasks import (
        bond_payments,
        dividends,
        stock_actions,
        stock_catalog_quotes,
        stock_scheduler,
    )

    async def settlement(engine, cursor):
        return bond_payments.BondPaymentProgress("ok", attempted=1, posted=1)

    monkeypatch.setattr(scheduler, "get_scheduler_settings", lambda: settings)
    monkeypatch.setattr(scheduler, "run", run_loop)
    monkeypatch.setattr(scheduler, "run_cycle", crypto)
    monkeypatch.setattr(stock_scheduler, "run_stock_cycle", unexpected)
    monkeypatch.setattr(stock_catalog_quotes, "run_catalog_quote_cycle", unexpected)
    monkeypatch.setattr(stock_actions, "run_stock_action_cycle", unexpected)
    monkeypatch.setattr(dividends, "run_dividend_cycle", unexpected)
    monkeypatch.setattr(bond_payments, "run_bond_payment_cycle", settlement)
    await scheduler.amain()

    assert observed == {
        "cycle": CycleResult("ok", accepted=1),
        "stock_cycle": CycleResult("ok"),
        "stock_demand_cycle": CycleResult("ok"),
        "catalog_quote_cycle": CycleResult("ok"),
        "action_cycle": CycleResult("ok"),
        "dividend_cycle": CycleResult("ok"),
        "settlement_cycle": CycleResult("ok", accepted=1),
    }


def _body() -> dict[str, Any]:
    body: dict[str, Any] = json.loads(FIXTURE.read_text())
    return body


def _router() -> respx.MockRouter:
    return respx.mock(assert_all_mocked=True, assert_all_called=False)


@pytest.fixture(scope="session")
def sched_settings() -> SchedulerSettings:
    # Provider HTTP is mocked; select the source whose behavior these cases prove.
    return SchedulerSettings(price_source="kraken")


@pytest_asyncio.fixture
async def sm(engine: AsyncEngine, clean_prices: None) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


async def _coin_ids(sm: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    async with sm() as s:
        rows = await s.execute(select(Coin.symbol, Coin.id))
        return {sym: cid for sym, cid in rows}


async def _prices(sm: async_sessionmaker[AsyncSession]) -> dict[str, Price]:
    async with sm() as s:
        rows = await s.execute(select(Coin.symbol, Price).join(Price, Price.coin_id == Coin.id))
        return {sym: price for sym, price in rows}


async def _cycle(
    sm: async_sessionmaker[AsyncSession],
    redis: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
    candidates: dict[int, Candidate],
    now: datetime = NOW,
) -> CycleResult:
    return await run_cycle(
        sessionmaker=sm,
        redis=redis,
        source=build_source(sched_settings, http),
        settings=sched_settings,
        candidates=candidates,
        now=lambda: now,
    )


async def test_happy_path_writes_15_prices_with_one_call(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    with _router() as mock:
        route = mock.get(TICKER_URL).respond(200, json=_body())
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=15, rejected=0)
    assert route.call_count == 1
    sent_pairs = set(route.calls.last.request.url.params["pair"].split(","))
    assert sent_pairs == set(_body()["result"])
    prices = await _prices(sm)
    assert len(prices) == 15
    assert all(p.as_of == NOW and p.source == "kraken" for p in prices.values())
    assert await redis_client.exists(LOCK_KEY) == 0


async def test_spike_rejected_then_confirmed_on_third_poll(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    ids = await _coin_ids(sm)
    btc = ids["BTC"]
    old_time = NOW - timedelta(minutes=1)
    async with sm() as s:
        await upsert_prices(s, [AcceptedPrice(btc, Decimal("80000"), old_time)], "kraken")
        await s.commit()
    body = _body()
    body["result"]["XXBTZUSD"]["a"][0] = "120010"
    body["result"]["XXBTZUSD"]["b"][0] = "119990"
    candidates: dict[int, Candidate] = {}
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=body)
        first = await _cycle(sm, redis_client, http, sched_settings, candidates, NOW)
        assert first == CycleResult("ok", accepted=14, rejected=1)
        row = (await _prices(sm))["BTC"]
        assert row.mid == Decimal("80000") and row.as_of == old_time
        assert candidates[btc].count == 1
        second = await _cycle(sm, redis_client, http, sched_settings, candidates, NOW)
        assert second.rejected == 1
        assert (await _prices(sm))["BTC"].mid == Decimal("80000")
        third = await _cycle(
            sm, redis_client, http, sched_settings, candidates, NOW + timedelta(seconds=1)
        )
    assert third == CycleResult("ok", accepted=15, rejected=0)
    row = (await _prices(sm))["BTC"]
    assert row.mid == Decimal("120000")
    assert btc not in candidates


async def test_invalid_and_missing_entries_keep_last_good(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    ids = await _coin_ids(sm)
    old_time = NOW - timedelta(minutes=2)
    async with sm() as s:
        await upsert_prices(
            s,
            [
                AcceptedPrice(ids["DOGE"], Decimal("0.08"), old_time),
                AcceptedPrice(ids["SOL"], Decimal("100"), old_time),
            ],
            "kraken",
        )
        await s.commit()
    body = _body()
    body["result"]["XDGUSD"]["b"][0] = "0"
    del body["result"]["SOLUSD"]
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=body)
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=13, rejected=2)
    prices = await _prices(sm)
    assert prices["DOGE"].mid == Decimal("0.08") and prices["DOGE"].as_of == old_time
    assert prices["SOL"].mid == Decimal("100") and prices["SOL"].as_of == old_time
    assert prices["BTC"].as_of == NOW


async def test_kraken_error_writes_nothing_and_releases_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json={"error": ["EQuery:Unknown asset pair"]})
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("source_error")
    assert await _prices(sm) == {}
    assert await redis_client.exists(LOCK_KEY) == 0


async def test_one_unknown_pair_does_not_stall_the_other_coins(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    full = _body()["result"]

    def respond(request: httpx.Request) -> httpx.Response:
        pairs = request.url.params["pair"].split(",")
        if "DOTUSD" in pairs:
            return httpx.Response(200, json={"error": ["EQuery:Unknown asset pair"]})
        return httpx.Response(200, json={"error": [], "result": {p: full[p] for p in pairs}})

    with _router() as mock:
        mock.get(TICKER_URL).mock(side_effect=respond)
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=14, rejected=1)
    prices = await _prices(sm)
    assert len(prices) == 14 and "DOT" not in prices


async def test_decimal_overflow_rejects_only_that_coin(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    body = _body()
    # 39 digits at 8 dp exceed the 28-digit Decimal context: quantize raises.
    body["result"]["XDGUSD"]["a"][0] = "1e30"
    body["result"]["XDGUSD"]["b"][0] = "1e30"
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=body)
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=14, rejected=1)
    prices = await _prices(sm)
    assert len(prices) == 14 and "DOGE" not in prices


async def test_mid_too_big_for_numeric_on_unpriced_coin_keeps_the_others(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    body = _body()
    # Fits quantize but not NUMERIC(20,8); a never-priced coin has no spike check.
    body["result"]["SOLUSD"]["a"][0] = "1e13"
    body["result"]["SOLUSD"]["b"][0] = "1e13"
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=body)
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=14, rejected=1)
    prices = await _prices(sm)
    assert len(prices) == 14 and "SOL" not in prices


@pytest.mark.parametrize("error", [ValueError("bad"), ArithmeticError("bad")])
async def test_per_coin_errors_reject_only_that_coin(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    caplog: pytest.LogCaptureFixture,
) -> None:
    real = scheduler.mid_from_ticker
    btc_entry = _body()["result"]["XXBTZUSD"]

    def flaky(entry: object) -> Decimal | None:
        if entry == btc_entry:
            raise error
        return real(entry)

    monkeypatch.setattr(scheduler, "mid_from_ticker", flaky)
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=_body())
        with caplog.at_level("WARNING", logger="app.tasks.scheduler"):
            result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result == CycleResult("ok", accepted=14, rejected=1)
    assert "symbol=BTC reason=invalid" in caplog.text
    assert "BTC" not in await _prices(sm)


async def test_no_transaction_is_held_open_across_the_source_call(
    clean_prices: None,
    redis_client: Redis,
    sched_settings: SchedulerSettings,
) -> None:
    import asyncio

    # Same server sched_settings as the scheduler engine, with a 200 ms idle-in-transaction
    # limit: a transaction left open across the slow source call gets its connection
    # terminated and the upsert fails.
    engine = create_async_engine(
        sched_settings.database_url,
        connect_args={"server_settings": {"idle_in_transaction_session_timeout": "200"}},
    )
    short_sm = async_sessionmaker(engine, expire_on_commit=False)
    checked_out: list[int] = []

    async def slow(pairs: Any) -> dict[str, Any]:
        checked_out.append(engine.pool.checkedout())  # type: ignore[attr-defined]
        await asyncio.sleep(0.6)
        result: dict[str, Any] = _body()["result"]
        return result

    try:
        result = await run_cycle(
            sessionmaker=short_sm,
            redis=redis_client,
            source=slow,
            settings=sched_settings,
            candidates={},
            now=lambda: NOW,
        )
    finally:
        await engine.dispose()
    assert checked_out == [0]
    assert result == CycleResult("ok", accepted=15, rejected=0)


async def test_lock_held_makes_no_call_and_keeps_other_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    await redis_client.set(LOCK_KEY, "someone-else", px=30_000)
    with _router() as mock:
        route = mock.get(TICKER_URL).respond(200, json=_body())
        result = await _cycle(sm, redis_client, http, sched_settings, {})
    assert result.status == "locked"
    assert route.call_count == 0
    assert await redis_client.get(LOCK_KEY) == "someone-else"
    assert await _prices(sm) == {}


async def test_release_never_deletes_a_foreign_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
) -> None:
    async def hijack(pairs: Any) -> dict[str, Any]:
        await redis_client.set(LOCK_KEY, "other-owner", px=30_000)
        raise KrakenError("boom", retryable=False)

    result = await run_cycle(
        sessionmaker=sm, redis=redis_client, source=hijack, settings=sched_settings, candidates={}
    )
    assert result.status == "source_error"
    assert await redis_client.get(LOCK_KEY) == "other-owner"


async def test_unexpected_exception_is_contained_and_lock_released(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
) -> None:
    async def broken(pairs: Any) -> dict[str, Any]:
        raise RuntimeError("bug")

    result = await run_cycle(
        sessionmaker=sm, redis=redis_client, source=broken, settings=sched_settings, candidates={}
    )
    assert result.status == "source_error"
    assert await redis_client.exists(LOCK_KEY) == 0


async def test_source_timeout_gives_source_error_and_releases_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    monkeypatch.setattr(scheduler, "SOURCE_TIMEOUT_S", 0.05)

    async def slow(pairs: Any) -> dict[str, Any]:
        await asyncio.sleep(2)
        return {}

    result = await run_cycle(
        sessionmaker=sm, redis=redis_client, source=slow, settings=sched_settings, candidates={}
    )
    assert result.status == "source_error"
    assert await redis_client.exists(LOCK_KEY) == 0
    assert scheduler.SOURCE_TIMEOUT_S < scheduler.LOCK_TTL_MS


def test_cycle_timeout_is_below_lock_ttl_with_margin() -> None:
    assert scheduler.SOURCE_TIMEOUT_S < scheduler.CYCLE_TIMEOUT_S
    # The margin covers the lock release (redis socket timeout 2 s) after the cycle.
    assert scheduler.CYCLE_TIMEOUT_S + 3 <= scheduler.LOCK_TTL_MS / 1000


async def test_slow_db_step_is_bounded_by_cycle_timeout_and_releases_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    monkeypatch.setattr(scheduler, "CYCLE_TIMEOUT_S", 0.1)

    async def slow_load(session: AsyncSession) -> list[Any]:
        await asyncio.sleep(5)
        return []

    monkeypatch.setattr(scheduler, "load_active_coins", slow_load)

    async def source(pairs: Any) -> dict[str, Any]:
        return {}

    loop = asyncio.get_running_loop()
    started = loop.time()
    result = await run_cycle(
        sessionmaker=sm, redis=redis_client, source=source, settings=sched_settings, candidates={}
    )
    assert loop.time() - started < 2
    assert result.status == "source_error"
    assert await redis_client.exists(LOCK_KEY) == 0


async def test_redis_unavailable_gives_lock_error(
    sm: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    dead = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=1)
    try:
        with _router() as mock:
            route = mock.get(TICKER_URL).respond(200, json=_body())
            result = await _cycle(sm, dead, http, sched_settings, {})
    finally:
        await dead.aclose()
    assert result.status == "lock_error"
    assert route.call_count == 0
    assert await _prices(sm) == {}


async def test_release_failure_is_logged_not_raised(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_eval(*args: Any, **kwargs: Any) -> None:
        raise RedisError("gone")

    monkeypatch.setattr(redis_client, "eval", failing_eval)

    async def empty(pairs: Any) -> dict[str, Any]:
        return {}

    result = await run_cycle(
        sessionmaker=sm, redis=redis_client, source=empty, settings=sched_settings, candidates={}
    )
    assert result.status == "ok"
    await redis_client.delete(LOCK_KEY)


async def test_no_active_coins_is_ok_without_source_call(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
) -> None:
    async with sm() as s:
        await s.execute(update(Coin).values(is_active=False))
        await s.commit()
    called = False

    async def source(pairs: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    try:
        result = await run_cycle(
            sessionmaker=sm,
            redis=redis_client,
            source=source,
            settings=sched_settings,
            candidates={},
        )
    finally:
        async with sm() as s:
            await s.execute(update(Coin).values(is_active=True))
            await s.commit()
    assert result == CycleResult("ok")
    assert not called


async def test_older_observation_does_not_move_as_of_back(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    http: httpx.AsyncClient,
    sched_settings: SchedulerSettings,
) -> None:
    with _router() as mock:
        mock.get(TICKER_URL).respond(200, json=_body())
        await _cycle(sm, redis_client, http, sched_settings, {}, NOW)
        before = await _prices(sm)
        await _cycle(sm, redis_client, http, sched_settings, {}, NOW - timedelta(minutes=5))
    after = await _prices(sm)
    assert {k: (v.mid, v.as_of) for k, v in after.items()} == {
        k: (v.mid, v.as_of) for k, v in before.items()
    }


async def test_load_active_coins_and_upsert_directly(
    sm: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _coin_ids(sm)
    async with sm() as s:
        coins = await load_active_coins(s)
        assert [c.symbol for c in coins][:2] == ["BTC", "ETH"]
        assert all(c.last_mid is None for c in coins)
        assert await upsert_prices(s, [], "kraken") == 0
        n = await upsert_prices(s, [AcceptedPrice(ids["BTC"], Decimal("1.5"), NOW)], "fake")
        assert n == 1
        newer = AcceptedPrice(ids["BTC"], Decimal("2.5"), NOW + timedelta(seconds=1))
        assert await upsert_prices(s, [newer], "kraken") == 1
        older = AcceptedPrice(ids["BTC"], Decimal("9"), NOW - timedelta(seconds=1))
        assert await upsert_prices(s, [older], "fake") == 0
        await s.commit()
    row = (await _prices(sm))["BTC"]
    assert (row.mid, row.source) == (Decimal("2.5"), "kraken")
    async with sm() as s:
        assert (await load_active_coins(s))[0].last_mid == Decimal("2.5")


async def test_build_source_fake_returns_seeded_pairs(
    sm: async_sessionmaker[AsyncSession], http: httpx.AsyncClient, sched_settings: SchedulerSettings
) -> None:
    fake_settings = sched_settings.model_copy(update={"price_source": "fake"})
    source = build_source(fake_settings, http)
    async with sm() as s:
        pairs = [c.kraken_pair for c in await load_active_coins(s)]
    assert len(await source(pairs)) == 15


def test_build_source_fake_refused_in_prod(
    http: httpx.AsyncClient, sched_settings: SchedulerSettings
) -> None:
    bad = sched_settings.model_copy(update={"price_source": "fake", "env": "prod"})
    with pytest.raises(RuntimeError, match="not allowed in prod"):
        build_source(bad, http)


async def test_build_source_kraken_calls_fetch_tickers(
    http: httpx.AsyncClient, sched_settings: SchedulerSettings
) -> None:
    source = build_source(sched_settings, http)
    with _router() as mock:
        route = mock.get(TICKER_URL).respond(200, json=_body())
        result = await source(["XXBTZUSD"])
    assert route.call_count == 1
    assert "XXBTZUSD" in result


async def test_stop_cancels_in_flight_cycle_and_releases_lock(
    sm: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    sched_settings: SchedulerSettings,
    tmp_path: Path,
) -> None:
    import asyncio

    in_source = asyncio.Event()

    async def hanging(pairs: Any) -> dict[str, Any]:
        in_source.set()
        await asyncio.sleep(30)  # a degraded Kraken, longer than the stop grace period
        return {}

    async def cycle() -> CycleResult:
        return await run_cycle(
            sessionmaker=sm,
            redis=redis_client,
            source=hanging,
            settings=sched_settings,
            candidates={},
        )

    stop = asyncio.Event()
    runner = asyncio.create_task(
        scheduler.run(cycle=cycle, interval=60, stop=stop, heartbeat=tmp_path / "hb")
    )
    await asyncio.wait_for(in_source.wait(), timeout=5)
    assert await redis_client.exists(LOCK_KEY) == 1
    stop.set()  # what the SIGTERM handler does
    await asyncio.wait_for(runner, timeout=5)
    assert await redis_client.exists(LOCK_KEY) == 0
    assert not (tmp_path / "hb").exists()
