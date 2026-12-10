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
# The stored close is from Dec 9. Move only the sandbox collection clock to
# the following day's eligible slot. The archived publisher capture is intact.
INITIAL = datetime(2026, 12, 10, 0, 16, tzinfo=UTC)
PENDING = datetime(2026, 12, 11, 0, 16, tzinfo=UTC)
EXPIRED = datetime(2026, 12, 12, 4, tzinfo=UTC)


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
    return {"initial": INITIAL, "pending": PENDING, "expired": EXPIRED}[state]


def set_clock(state):
    checked_url("DATABASE_URL", "birja")
    if state not in {"initial", "pending", "expired"}:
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
        async with enrolled_migrator(admin, revisions=["0033"]) as migrator, migrator.begin() as db:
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
    """Use a restricted session only for the metal endpoints in the shared fixture."""
    import re

    from fastapi import Request
    from app.core.deps import get_db
    from app.services import metal_markets
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    checked_url("DATABASE_URL", "birja")
    app_url = checked_url("BIRJA_E2E_METAL_APP_URL", "birja_app")
    metal_markets.metal_clock = clock
    previous = app.router.lifespan_context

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
        if re.fullmatch(r"/api/v2/(?:metals(?:/[A-Z]{3})?|portfolios/\d+/metals/.+)", request.url.path):
            async with request.app.state.metal_sessions() as session:
                yield session
        else:
            async for session in get_db(request):
                yield session

    app.router.lifespan_context = lifespan
    app.dependency_overrides[get_db] = isolated_db
    return app


def daily_payload(for_date, *, replace_price):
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
            price = base if replace_price and delta else base - Decimal(delta)
            if replace_price and not delta:
                price += Decimal("2000" if symbol == "XAU" else "1")
            values.extend((price, price + 1, price - 1, price))
        writer.writerow([(for_date - timedelta(days=delta)).isoformat(), *values])
    return csv_text.getvalue().encode()


async def collect(state):
    """Run the real configured scheduler loop in a fresh process with a mock HTTP peer."""
    import httpx
    from app.core.config import get_scheduler_settings
    from app.services import metal_daily
    from app.tasks import metal_scheduler, scheduler
    from sqlalchemy import text

    checked_url("DATABASE_URL", "birja_scheduler")
    assert get_scheduler_settings().metal_collection_enabled
    times = {"initial": INITIAL, "advanced": PENDING}
    at = times[state]
    payload = daily_payload(at.date() - timedelta(days=1), replace_price=state == "advanced")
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
        async with sessionmaker() as db:
            role = await db.scalar(text("SELECT session_user"))
        result = await original_cycle(sessionmaker=sessionmaker, http=http, clock=lambda: at)
        results.append({"role": role, "accepted": result.accepted, "attempts": attempts})
        stop.set()
        return result

    metal_daily.new_daily_client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(reply), trust_env=False
    )
    metal_scheduler.run_metal_cycle = controlled_cycle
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
                SELECT a.id, a.cash::numeric(20,2)::text, a.user_id FROM accounts a JOIN users u ON a.user_id=u.id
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
            untouched_writes = await db.scalar(text("""
                SELECT (SELECT count(*) FROM trades WHERE portfolio_id=:untouched) +
                       (SELECT count(*) FROM holdings WHERE portfolio_id=:untouched)
            """), {"untouched": ids["untouched"]})
        worker = create_async_engine(checked_url("BIRJA_E2E_BOND_SCHEDULER_URL", "birja_scheduler"))
        try:
            async with worker.begin() as db:
                await db.execute(text("SET TRANSACTION READ ONLY"))
                slots = (await db.execute(text("""
                    SELECT utc_day::text, slot, state FROM metal_collection_slots ORDER BY utc_day, slot
                """))).mappings().all()
        finally:
            await worker.dispose()
        cash = {row.id: row.cash for row in portfolios}
        print(json.dumps({"cash": cash[ids["selected"]], "untouched_cash": cash[ids["untouched"]],
                          "untouched_writes": untouched_writes, "positions": list(map(dict, positions)),
                          "trades": list(map(dict, trades)), "slots": list(map(dict, slots))}))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"initial", "advanced"}:
        raise ValueError("Requires one isolated fixture collection phase")
    asyncio.run(collect(sys.argv[1]))
