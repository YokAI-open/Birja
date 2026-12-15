"""Guarded offline scheduler transport and SQL reconciliation for browser tests."""

import asyncio
import csv
import io
import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, "/app")
ARCHIVE = Path("/phase32-metal-inputs.json")
ARCHIVE_SHA256 = "e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70"
CLOCK_FILE = Path("/tmp/birja-e2e-metal-clock")
PORTFOLIO_CLOCK_FILE = Path("/tmp/birja-e2e-metal-portfolio-clock")
SCHEDULER_CLOCK_FILE = Path("/metal-e2e-clock")
# The stored close is from Dec 9. Move only the sandbox collection clock to
# the following day's eligible slot. The archived publisher capture is intact.
INITIAL = datetime(2026, 12, 10, 0, 16, tzinfo=UTC)
PENDING = datetime(2026, 12, 11, 0, 16, tzinfo=UTC)
EXPIRED = datetime(2026, 12, 14, 4, tzinfo=UTC)
PORTFOLIO_COMPLETE = datetime(2026, 12, 12, 0, 16, tzinfo=UTC)
PORTFOLIO_PARTIAL = datetime(2026, 12, 13, 0, 16, tzinfo=UTC)
PORTFOLIO_CAPTURE = PORTFOLIO_COMPLETE.replace(hour=22, minute=30)
PORTFOLIO_NEAR_EXPIRY = PORTFOLIO_PARTIAL.replace(hour=3, minute=59, second=52)
PORTFOLIO_AFTER_EXPIRY = PORTFOLIO_NEAR_EXPIRY.replace(hour=22, minute=30, second=0)
PORTFOLIO_CLOCKS = {
    "initial": INITIAL,
    "complete": PORTFOLIO_COMPLETE,
    "near-expiry": PORTFOLIO_NEAR_EXPIRY,
    "after-expiry": PORTFOLIO_AFTER_EXPIRY,
}
COLLECTION_CLOCKS = {
    "initial": INITIAL,
    "advanced": PENDING,
    "portfolio": PORTFOLIO_COMPLETE,
    "portfolio-partial": PORTFOLIO_PARTIAL,
    "later": datetime(2026, 12, 15, 0, 16, tzinfo=UTC),
}


def checked_url(name, user):
    url = os.environ[name]
    parsed = urlsplit(url)
    if (
        os.environ.get("BIRJA_E2E_METALS") != "1"
        or os.environ.get("BIRJA_E2E_GUARD") != "phase09-isolated"
        or os.environ.get("COMPOSE_PROJECT_NAME") != "birja-phase09-e2e-test"
        or os.environ.get("ENV") != "dev"
        or (parsed.scheme, parsed.hostname, parsed.username, parsed.path)
        != ("postgresql+asyncpg", "postgres", user, "/birja")
        or os.environ.get("ALPACA_API_KEY")
        or os.environ.get("ALPACA_SECRET_KEY")
    ):
        raise RuntimeError("Metal fixture requires the disposable Compose database")
    return url


def archive_rows():
    raw = ARCHIVE.read_bytes()
    if sha256(raw).hexdigest() != ARCHIVE_SHA256:
        raise RuntimeError("The retained metal source input does not match Phase 32")
    rows = json.loads(raw)["metals"]
    if [row["symbol"] for row in rows] != ["XAU", "XAG", "XPT"]:
        raise RuntimeError("Unexpected retained instrument list")
    return rows


def clock():
    state = CLOCK_FILE.read_text() if CLOCK_FILE.exists() else "initial"
    return {"initial": INITIAL, "pending": PENDING - timedelta(seconds=1),
            "advanced": PENDING, "expired": EXPIRED}[state]


def set_clock(state):
    checked_url("DATABASE_URL", "birja")
    if state not in {"initial", "pending", "advanced", "expired"}:
        raise ValueError("Invalid isolated metal clock")
    pending = CLOCK_FILE.with_suffix(".pending")
    pending.write_text(state)
    pending.replace(CLOCK_FILE)


async def prepare(enrolled_migrator):
    from app.db.metal_bootstrap import MetalReviewInput, apply_metal_source_review
    from app.db.schema_contract import require_schema
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    admin = create_async_engine(checked_url("DATABASE_URL", "birja"))
    app_url = checked_url("BIRJA_E2E_METAL_APP_URL", "birja_app")
    worker_url = checked_url("BIRJA_E2E_BOND_SCHEDULER_URL", "birja_scheduler")
    scopes = {}
    for row in archive_rows():
        review = row["daily"]["review"]
        scopes[row["symbol"]] = {
            "terms_revision": review["revision"],
            **{name: review[name] for name in (
                "purposes", "receipt_fields", "retention_conditions", "retirement_terms"
            )},
        }
    review = MetalReviewInput.model_validate({
        "revision": 1,
        "source": "worldspotrate",
        "endpoint": "https://worldspotrate.com/api/data/metals-daily.csv",
        "basis": "utc_daily_composite_close",
        "terms_url": "https://worldspotrate.com/data/",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "reviewed_at": INITIAL - timedelta(days=1),
        "valid_until": INITIAL + timedelta(days=14),
        "withdrawn": False,
        "scopes": scopes,
    })
    try:
        async with enrolled_migrator(admin, revisions=["0034"]) as migrator, migrator.begin() as db:
            revision = await require_schema(await db.connection(), consumer="metal")
            publisher = await db.scalar(text("SELECT session_user"))
            await apply_metal_source_review(await db.connection(), review, now=INITIAL)
        async with admin.begin() as db:
            for name, url in (("birja_app", app_url), ("birja_scheduler", worker_url)):
                current = (await db.execute(text("""
                    SELECT rolcanlogin, rolsuper, rolcreaterole, rolcreatedb, rolreplication,
                           rolbypassrls, rolinherit
                    FROM pg_roles WHERE rolname=:name
                """), {"name": name})).one()
                if any(current[1:]):
                    raise RuntimeError("Unexpected flags for a disposable metal role")
                if not current.rolcanlogin:
                    statement = await db.scalar(text("""
                        SELECT format('ALTER ROLE %I LOGIN PASSWORD %L',
                                      CAST(:name AS text), CAST(:password AS text))
                    """), {"name": name, "password": urlsplit(url).password})
                    await db.exec_driver_sql(statement)
        identities = {}
        for kind, url in (("app", app_url), ("scheduler", worker_url)):
            worker = create_async_engine(url)
            try:
                async with worker.connect() as conn:
                    await require_schema(conn, consumer="metal")
                    role = (await conn.execute(text("SELECT session_user, current_user"))).one()
                    if role[0] != role[1]:
                        raise RuntimeError("Expected the directly authenticated identity")
                    identities[kind] = role[0]
            finally:
                await worker.dispose()
        print(json.dumps({"revision": revision, "publisher": publisher, **identities}))
    finally:
        await admin.dispose()


def capture_metal_requests(app):
    """Use the restricted app role for metal endpoints and the selected scenario."""
    import re

    from fastapi import Request
    from app.api.v2 import portfolios
    from app.core.deps import get_db
    from app.services import metal_markets
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    checked_url("DATABASE_URL", "birja")
    app_url = checked_url("BIRJA_E2E_METAL_APP_URL", "birja_app")
    metal_markets.metal_clock = clock
    previous = app.router.lifespan_context
    original_detail = portfolios.get_portfolio
    original_daily = portfolios.read_portfolio_daily_history

    def case():
        return json.loads(PORTFOLIO_CLOCK_FILE.read_text()) if PORTFOLIO_CLOCK_FILE.exists() else {}

    async def detail(db, *, portfolio, settings):
        selected = case()
        now = PORTFOLIO_CLOCKS[selected["state"]] if portfolio.portfolio_id == selected.get("root") else None
        return await original_detail(db, portfolio=portfolio, settings=settings, now=now)

    async def daily(db, *, owner_id, show_stock_values=True):
        selected = case()
        if owner_id == selected.get("owner"):
            return await original_daily(
                db, owner_id=owner_id, show_stock_values=show_stock_values,
                clock=lambda: PORTFOLIO_CLOCKS[selected["state"]],
            )
        return await original_daily(db, owner_id=owner_id, show_stock_values=show_stock_values)

    portfolios.get_portfolio = detail
    portfolios.read_portfolio_daily_history = daily

    @asynccontextmanager
    async def lifespan(application):
        async with previous(application):
            engine = create_async_engine(app_url)
            application.state.metal_sessions = async_sessionmaker(engine, expire_on_commit=False)
            try:
                yield
            finally:
                await engine.dispose()

    async def isolated_db(request: Request):
        path = request.url.path
        root = case().get("root")
        root_routes = (
            f"/api/v2/portfolios/{root}",
            f"/api/v2/portfolios/{root}/event-history",
            "/api/v2/portfolios/value-history",
        )
        if (
            re.fullmatch(r"/api/v2/(?:metals(?:/[A-Z]{3})?|portfolios/\d+/metals/.+)", path)
            or request.method == "GET" and path in root_routes
        ):
            async with request.app.state.metal_sessions() as session:
                yield session
        else:
            async for session in get_db(request):
                yield session

    app.router.lifespan_context = lifespan
    app.dependency_overrides[get_db] = isolated_db
    return app


def daily_payload(for_date, *, state):
    source_cols = {"gold": "XAU", "silver": "XAG", "platinum": "XPT"}
    prices = {row["symbol"]: Decimal(row["daily"]["observation"]["reference"])
              for row in archive_rows()}
    csv_text = io.StringIO(newline="")
    writer = csv.writer(csv_text)
    writer.writerow(["date", *[f"{name}_{field}" for name in source_cols
                                for field in ("open", "high", "low", "close")]])
    for delta in (1, 0):
        values = []
        for symbol in source_cols.values():
            base = prices[symbol]
            price = base if state == "advanced" and delta else base - Decimal(delta)
            if state == "advanced" and not delta:
                price += Decimal("2000" if symbol == "XAU" else "1")
            if state == "later":
                price += 11
            if state in {"portfolio", "portfolio-partial"}:
                price = {"XAU": Decimal("3900.005"), "XAG": Decimal("51.25"),
                         "XPT": Decimal("1450.005")}[symbol]
                if state == "portfolio-partial" and symbol != "XAG" and not delta:
                    price += Decimal("0.000001")
                if state == "portfolio" and delta:
                    price -= 1
            values.extend((price, price + 1, price - 1, price))
        writer.writerow([(for_date - timedelta(days=delta)).isoformat(), *values])
    return csv_text.getvalue().encode()


async def collect(state, *, service=False):
    """Exercise the scheduler with a fixed clock and an isolated HTTP peer."""
    import httpx
    from app.core.config import get_scheduler_settings
    from app.services import metal_daily
    from app.tasks.metal_readiness import read_status
    from app.tasks import metal_scheduler, scheduler
    from sqlalchemy import text

    checked_url("DATABASE_URL", "birja_scheduler")
    assert get_scheduler_settings().metal_collection_enabled
    at = COLLECTION_CLOCKS[state]
    payload = daily_payload(at.date() - timedelta(days=1), state=state)
    attempts = 0

    class IdentityStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield payload

    def reply(request):
        nonlocal attempts
        if request.method != "GET" or str(request.url) != metal_daily.WORLDSPOTRATE_DAILY_ENDPOINT:
            raise RuntimeError("Unexpected fixture transport request")
        attempts += 1
        return httpx.Response(200, headers={"Content-Type": "text/csv"}, stream=IdentityStream())

    stop = asyncio.Event()
    results = []
    original_cycle = metal_scheduler.run_metal_cycle

    async def controlled_cycle(*, sessionmaker, http):
        if service and results:
            return await original_cycle(sessionmaker=sessionmaker, http=http, clock=lambda: at)
        async with sessionmaker() as db:
            role = await db.scalar(text("SELECT session_user"))
        if service:
            before = await read_status(sessionmaker, collection_enabled=True, clock=lambda: at)
        result = await original_cycle(sessionmaker=sessionmaker, http=http, clock=lambda: at)
        receipt = {"role": role, "accepted": result.accepted, "attempts": attempts}
        results.append(receipt)
        if service:
            after = await read_status(sessionmaker, collection_enabled=True, clock=lambda: at)
            print("METAL_E2E " + json.dumps({
                **receipt, "stage": state,
                "before": before.model_dump(mode="json"),
                "after": after.model_dump(mode="json"),
            }), flush=True)
        else:
            stop.set()
        return result

    metal_daily.new_daily_client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(reply), trust_env=False
    )
    metal_scheduler.run_metal_cycle = controlled_cycle
    if service:
        # Preserve normal service startup, health and SIGTERM handling.
        await scheduler.amain()
        return
    # The scheduler's normal log stream is not the JSON receipt channel.
    scheduler.configure_logging = lambda: logging.getLogger().setLevel(logging.CRITICAL)
    await asyncio.wait_for(scheduler.amain(stop), timeout=12)
    if len(results) != 1:
        raise RuntimeError("The ordinary scheduler did not run exactly one controlled cycle")
    print(json.dumps(results[0]))


async def facts(selected, untouched):
    """Inspect synthetic portfolio ledger and durable slot facts with no writes."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    ids = {"selected": int(selected), "untouched": int(untouched)}
    if not 0 < min(ids.values()) < max(ids.values()) <= 9223372036854775807:
        raise ValueError("Expected two owned disposable portfolio identities")
    engine = create_async_engine(checked_url("BIRJA_E2E_METAL_APP_URL", "birja_app"))
    try:
        async with engine.begin() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            if await db.scalar(text("SELECT session_user")) != "birja_app":
                raise RuntimeError("Expected the real restricted app session")
            portfolios = (await db.execute(text("""
                SELECT a.id, a.cash::numeric(20,2)::text, a.user_id, a.closed_at::text
                FROM accounts a JOIN users u ON a.user_id=u.id
                WHERE a.id IN (:selected, :untouched) AND u.email LIKE 'e2e-%@example.com'
                ORDER BY a.id
            """), ids)).all()
            if len(portfolios) != 2 or portfolios[0].user_id != portfolios[1].user_id:
                raise RuntimeError("Reconciliation is only for the selected disposable owner")
            positions = (await db.execute(text("""
                SELECT c.symbol, h.quantity::text, h.cost_basis::text FROM holdings h
                JOIN coins c ON c.id=h.coin_id
                WHERE h.portfolio_id=:selected AND c.asset_class='metal' ORDER BY c.symbol
            """), {"selected": ids["selected"]})).mappings().all()
            trades = (await db.execute(text("""
                SELECT c.symbol, t.side, t.id::text, t.quantity::text, t.cash_delta::numeric(20,2)::text,
                       f.cash_before::numeric(20,2)::text, f.cash_after::numeric(20,2)::text, f.quantity_before::text,
                       f.quantity_after::text, f.executed_at::text, o.price_date::text,
                       o.price::numeric(20,8)::text, o.source, o.basis
                FROM metal_fill_facts f JOIN trades t ON t.id=f.trade_id
                JOIN coins c ON c.id=t.coin_id JOIN metal_observations o ON o.id=f.observation_id
                WHERE f.portfolio_id=:selected ORDER BY t.id
            """), {"selected": ids["selected"]})).mappings().all()
            sibling_writes = await db.scalar(text("""
                SELECT (SELECT count(*) FROM trades WHERE portfolio_id=:untouched) +
                       (SELECT count(*) FROM holdings WHERE portfolio_id=:untouched)
            """), {"untouched": ids["untouched"]})
            daily = (await db.execute(text("""
                SELECT id::text, utc_day::text, captured_at::text, total_value::text, valuation_complete
                FROM portfolio_daily_values WHERE portfolio_id=:selected ORDER BY utc_day
            """), ids)).mappings().all()
            daily_metals = (await db.execute(text("""
                SELECT d.utc_day::text, c.symbol, h.quantity::text, h.cost_basis::text,
                       h.current_value::text, h.unrealized_pl::text, h.unrealized_pl_percent::text,
                       h.allocation_percent::text, h.unavailable_reason, h.observation_id::text,
                       h.valuation_review_revision::text, o.price_date::text
                FROM portfolio_daily_metal_values h JOIN portfolio_daily_values d ON d.id=h.daily_value_id
                JOIN coins c ON c.id=h.coin_id LEFT JOIN metal_observations o ON o.id=h.observation_id
                WHERE d.portfolio_id=:selected ORDER BY d.utc_day, c.sort_order, c.id
            """), ids)).mappings().all()
        worker = create_async_engine(checked_url("BIRJA_E2E_BOND_SCHEDULER_URL", "birja_scheduler"))
        try:
            async with worker.begin() as db:
                await db.execute(text("SET TRANSACTION READ ONLY"))
                slots = (await db.execute(text("""
                    SELECT utc_day::text, slot, state FROM metal_collection_slots
                    WHERE utc_day <= DATE '2026-12-11' ORDER BY utc_day, slot
                """))).mappings().all()
        finally:
            await worker.dispose()
        cash = {row.id: row.cash for row in portfolios}
        print(json.dumps({"cash": cash[ids["selected"]], "untouched_cash": cash[ids["untouched"]],
                          "untouched_writes": sibling_writes, "positions": list(map(dict, positions)),
                          "trades": list(map(dict, trades)), "slots": list(map(dict, slots)),
                          "closed_at": portfolios[0].closed_at,
                          "daily": list(map(dict, daily)), "daily_metals": list(map(dict, daily_metals))}))
    finally:
        await engine.dispose()


async def portfolio_owner(engine, portfolio):
    from sqlalchemy import text

    if not 0 < portfolio <= 9223372036854775807:
        raise ValueError("Expected a disposable portfolio identity")
    async with engine.connect() as conn:
        return (await conn.execute(text("""
            SELECT a.user_id FROM accounts a JOIN users u ON u.id=a.user_id
            WHERE a.id=:portfolio AND u.email LIKE 'e2e-%@example.com'
        """), {"portfolio": portfolio})).scalar_one()


async def portfolio_clock(portfolio, state):
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(checked_url("DATABASE_URL", "birja"))
    try:
        assert state in PORTFOLIO_CLOCKS
        root = int(portfolio)
        owner = await portfolio_owner(engine, root)
        pending = PORTFOLIO_CLOCK_FILE.with_suffix(".pending")
        pending.write_text(json.dumps({"root": root, "owner": owner, "state": state}))
        pending.replace(PORTFOLIO_CLOCK_FILE)
    finally:
        await engine.dispose()


async def capture(portfolio, state):
    from app.core.config import get_scheduler_settings
    from app.db.schema_contract import require_schema
    from app.tasks.portfolio_daily_values import DailyValueCursor, run_portfolio_daily_capture
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    root = int(portfolio)
    if not 0 < root <= 9223372036854775807:
        raise ValueError("Expected a disposable portfolio identity")
    at = {"complete": PORTFOLIO_CAPTURE, "after-expiry": PORTFOLIO_AFTER_EXPIRY}[state]
    engine = create_async_engine(checked_url("DATABASE_URL", "birja_scheduler"))
    try:
        async with engine.connect() as conn:
            revision = await require_schema(conn, consumer="portfolio_daily")
            role = await conn.scalar(text("SELECT session_user"))
            assert (revision, role) == ("0034", "birja_scheduler")
        result = await run_portfolio_daily_capture(
            sessionmaker=async_sessionmaker(engine), settings=get_scheduler_settings(),
            cursor=DailyValueCursor(at.date(), root - 1), clock=lambda: at,
        )
        print(json.dumps({"role": role, "revision": revision, "accepted": result.accepted,
                          "rejected": result.rejected}))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    operation, *args = sys.argv[1:]
    if operation == "scheduler-service" and not args:
        checked_url("DATABASE_URL", "birja_scheduler")
        state = SCHEDULER_CLOCK_FILE.read_text().strip()
        if state not in {"initial", "later"}:
            raise RuntimeError("Invalid isolated scheduler clock")
        asyncio.run(collect(state, service=True))
    elif operation in COLLECTION_CLOCKS and not args:
        asyncio.run(collect(operation))
    elif operation == "portfolio-clock" and len(args) == 2:
        asyncio.run(portfolio_clock(*args))
    elif operation == "capture" and len(args) == 2:
        asyncio.run(capture(*args))
    else:
        raise ValueError("Requires one isolated metal fixture operation")
