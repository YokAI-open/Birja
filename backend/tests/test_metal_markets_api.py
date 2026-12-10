from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services import metal_markets
from app.tasks.metal_scheduler import run_metal_cycle
from tests.helpers import OutboxSender, sign_in, unique_email
from tests.test_metal_daily import CLOSES, DAY, RECEIVED, daily_body, stream_response
from tests.test_metal_scheduler import ControlledClock, MetalDatastores
from tests.test_metal_scheduler import metal_db as metal_db


async def _publish(metal_db: MetalDatastores, *, closes: tuple[str, ...] = CLOSES) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: stream_response(daily_body(closes=closes)))
    ) as provider:
        await run_metal_cycle(
            sessionmaker=metal_db.scheduler, http=provider, clock=ControlledClock()
        )


async def test_private_metal_discovery_preserves_original_exact_price(
    metal_db: MetalDatastores,
    auth_client: httpx.AsyncClient,
    outbox: OutboxSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db)
    monkeypatch.setattr(metal_markets, "metal_clock", ControlledClock())
    unauthorized = await auth_client.get("/api/v2/metals")
    assert unauthorized.status_code == 401
    assert unauthorized.headers["cache-control"] == "no-store"
    await sign_in(auth_client, outbox, unique_email("metal-discovery"))
    response = await auth_client.get("/api/v2/metals")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    rows = response.json()["items"]
    assert [row["symbol"] for row in rows] == ["XAU", "XAG", "XPT"]
    assert [row["name"] for row in rows] == ["Gold", "Silver", "Platinum"]
    for row, expected in zip(rows, CLOSES, strict=True):
        assert row["state"] == "ready"
        assert datetime.fromisoformat(row["as_of"]) == RECEIVED
        assert datetime.fromisoformat(row["valid_until"]) == RECEIVED + timedelta(
            hours=27, minutes=45
        )
        mark = row["mark"]
        assert mark["quote_id"].isdigit()
        assert isinstance(mark["price"], str)
        assert Decimal(mark["price"]) == Decimal(expected)
        assert mark["price_date"] == DAY.isoformat()
        assert datetime.fromisoformat(mark["observed_at"]) == RECEIVED - timedelta(
            days=1, minutes=15
        )
        assert datetime.fromisoformat(mark["published_at"]) == RECEIVED
        assert (mark["source"], mark["mode"], mark["basis"]) == (
            "worldspotrate",
            "daily_reference",
            "utc_daily_composite_close",
        )
        assert "terms_url" not in mark and "review_revision" not in row
        detail = await auth_client.get(f"/api/v2/metals/{row['symbol']}")
        assert detail.status_code == 200 and detail.json() == row
    unknown = await auth_client.get("/api/v2/metals/ABC")
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "metal_not_found"
    assert unknown.headers["cache-control"] == "no-store"


async def test_metal_discovery_stops_orders_at_original_deadline_after_grace(
    metal_db: MetalDatastores,
    auth_client: httpx.AsyncClient,
    outbox: OutboxSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db)
    clock = ControlledClock(RECEIVED + timedelta(hours=24))
    monkeypatch.setattr(metal_markets, "metal_clock", clock)
    await sign_in(auth_client, outbox, unique_email("metal-grace"))
    grace = (await auth_client.get("/api/v2/metals/XAU")).json()
    assert grace["state"] == "publication_pending"
    assert grace["mark"]["price_date"] == DAY.isoformat()
    clock.now = datetime.fromisoformat(grace["valid_until"])
    expired = (await auth_client.get("/api/v2/metals/XAU")).json()
    assert expired["state"] == "price_expired"
    assert expired["valid_until"] is None
    assert expired["mark"] == grace["mark"]


async def test_review_expiry_keeps_licensed_mark_and_withdrawal_hides_it(
    metal_db: MetalDatastores,
    auth_client: httpx.AsyncClient,
    outbox: OutboxSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expires = RECEIVED + timedelta(hours=1)
    await metal_db.review(1, valid_until=expires)
    await _publish(metal_db)
    clock = ControlledClock()
    monkeypatch.setattr(metal_markets, "metal_clock", clock)
    await sign_in(auth_client, outbox, unique_email("metal-review"))
    initial = (await auth_client.get("/api/v2/metals/XPT")).json()
    assert initial["state"] == "ready"
    assert datetime.fromisoformat(initial["valid_until"]) == expires
    clock.now = expires
    expired = (await auth_client.get("/api/v2/metals/XPT")).json()
    assert expired["state"] == "review_unavailable" and expired["valid_until"] is None
    assert expired["mark"] == initial["mark"]
    await metal_db.review(2, withdrawn=True)
    withdrawn = (await auth_client.get("/api/v2/metals/XPT")).json()
    assert withdrawn["state"] == "review_unavailable" and withdrawn["valid_until"] is None
    assert withdrawn["mark"] is None


async def test_restricted_application_role_sees_only_admitted_independent_marks(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db, closes=("3829", *CLOSES[1:]))
    engine = create_async_engine(metal_db.owner.url)

    @event.listens_for(engine.sync_engine, "begin")
    def assume_application_role(conn: Connection) -> None:
        conn.exec_driver_sql("SET LOCAL ROLE birja_app")

    try:
        async with async_sessionmaker(engine)() as db:
            assert await db.scalar(text("SELECT current_user")) == "birja_app"
            gold, silver, platinum = await metal_markets.list_metal_markets(db, as_of=RECEIVED)
            assert gold.state == "price_missing" and gold.mark is None and gold.valid_until is None
            assert silver.state == platinum.state == "ready"
            assert silver.review_revision == platinum.review_revision == 1
            assert silver.mark is not None and platinum.mark is not None
    finally:
        await engine.dispose()
