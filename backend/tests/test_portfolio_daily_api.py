"""Private daily-series responses on the real authenticated PostgreSQL API."""

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.security import create_access_token
from app.db.metal_bootstrap import enroll_metal_roster
from app.main import create_app
from app.services import portfolio_daily_values as history
from tests.test_metal_daily_portfolio import record
from tests.test_metal_valuation import VALUED, review
from tests.test_metal_valuation import observation as metal_observation
from tests.test_migrations import install_runtime_grants_for_revision
from tests.test_portfolio_creation import authority, close, management_api, post
from tests.test_portfolio_daily_schema import (
    OBSERVATION,
    observation,
    run_migration,
    scratch_database,
)
from tests.test_portfolio_management_authority import owner

__all__ = ["authority", "management_api", "scratch_database"]

URL = "/api/v2/portfolios/value-history"
TODAY = date(2026, 11, 26)


async def create(api, name, *, foreign=False):
    response = await post(api, name, client=api.other if foreign else api.client)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def seed(conn, uid, root, day, total):
    await conn.execute(
        OBSERVATION,
        observation(
            uid,
            root,
            day=day,
            capture=datetime.combine(day, time(22, 15), UTC),
            total=Decimal(total) if total is not None else None,
            complete=total is not None,
        ),
    )


def assert_private(response):
    assert response.headers["cache-control"] == "no-store"
    assert "cookie" in response.headers["vary"].lower()


async def test_exact_frozen_metal_daily_points_add_only_owned_details(
    management_api, authority, monkeypatch
):
    api = management_api
    _, migrator, admin = authority
    complete = await create(api, "Gold")
    incomplete = await create(api, "Gold and silver")
    sibling = await create(api, "Cash")
    foreign = await create(api, "Foreign silver", foreign=True)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return VALUED

    monkeypatch.setattr(history, "datetime", FixedClock)
    async with migrator.begin() as conn:
        await enroll_metal_roster(conn)
        metals = dict(
            (await conn.execute(text("SELECT symbol,id FROM coins WHERE asset_class='metal'")))
            .tuples()
            .all()
        )
        await seed(conn, api.uid, complete, VALUED.date() - timedelta(days=1), "10000.00")
        for owner_id, root, symbol, basis in (
            (api.uid, complete, "XAU", "3.83"),
            (api.uid, incomplete, "XAU", "3.83"),
            (api.uid, incomplete, "XAG", "0.05"),
            (api.other_uid, foreign, "XAG", "1.11"),
        ):
            await conn.execute(
                text("""
                    INSERT INTO holdings(user_id,portfolio_id,coin_id,quantity,cost_basis)
                    VALUES (:owner,:root,:coin,0.001,:basis)
                """),
                {"owner": owner_id, "root": root, "coin": metals[symbol], "basis": Decimal(basis)},
            )
    async with async_sessionmaker(migrator).begin() as db:
        db.add(review())
        await db.flush()
        quote = metal_observation(coin_id=metals["XAU"])
        del quote.id
        db.add(quote)
    for owner_id, root in (
        (api.uid, complete),
        (api.uid, incomplete),
        (api.uid, sibling),
        (api.other_uid, foreign),
    ):
        assert await record(admin, owner_id, root)
    async with async_sessionmaker(migrator).begin() as db:
        db.add(review(2, reviewed_at=VALUED, withdrawn=True))

    res = await api.client.get(URL)
    assert_private(res)
    assert res.status_code == 200, res.text
    gold = {
        "symbol": "XAU",
        "quantity": "0.00100000",
        "cost_basis": "3.83000000",
        "current_value": "3.90",
        "unrealized_pl": "0.07",
        "unrealized_pl_percent": "1.83",
        "allocation_percent": "0.04",
        "unavailable_reason": None,
    }
    silver = {
        "symbol": "XAG",
        "quantity": "0.00100000",
        "cost_basis": "0.05000000",
        "current_value": None,
        "unrealized_pl": None,
        "unrealized_pl_percent": None,
        "allocation_percent": None,
        "unavailable_reason": "price_missing",
    }
    today = {
        "utc_day": VALUED.date().isoformat(),
        "captured_at": VALUED.isoformat().replace("+00:00", "Z"),
        "total_value": "10000.00",
        "valuation_complete": True,
    }
    saved = res.json()["portfolios"]
    assert saved == [
        {
            "portfolio_id": str(complete),
            "points": [
                {**today, "utc_day": "2026-12-09", "captured_at": "2026-12-09T22:15:00Z"},
                {**today, "total_value": "10003.90", "metal_holdings": [gold]},
            ],
        },
        {
            "portfolio_id": str(incomplete),
            "points": [
                {
                    **today,
                    "total_value": None,
                    "valuation_complete": False,
                    "metal_holdings": [{**gold, "allocation_percent": None}, silver],
                }
            ],
        },
        {"portfolio_id": str(sibling), "points": [today]},
    ]
    other = await api.other.get(URL)
    assert other.json()["portfolios"] == [
        {
            "portfolio_id": str(foreign),
            "points": [
                {
                    **today,
                    "total_value": None,
                    "valuation_complete": False,
                    "metal_holdings": [{**silver, "cost_basis": "1.11000000"}],
                }
            ],
        }
    ]
    await close(api, str(complete))
    after_close = await api.client.get(URL)
    assert after_close.status_code == 200
    assert after_close.json()["portfolios"] == saved[1:]


async def test_exact_private_daily_series_bounds_and_independent_owners(
    management_api, monkeypatch
):
    api = management_api

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.combine(TODAY, time(0, 30), UTC)

    monkeypatch.setattr(history, "datetime", FixedClock)
    empty = await api.client.get(URL)
    assert_private(empty)
    assert empty.json() == {"start_day": "2026-10-28", "end_day": "2026-11-26", "portfolios": []}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api.app), base_url="https://test"
    ) as client:
        anon = await client.get(URL)
    assert_private(anon)
    assert anon.status_code == 401

    first = await create(api, "First")
    closed = await create(api, "Closed")
    foreign = await create(api, "Foreign", foreign=True)
    large = 9007199254740993
    async with api.migrator.begin() as conn:
        await conn.execute(
            text("""
                INSERT INTO accounts(id,user_id,name,name_key,cash,starting_cash)
                OVERRIDING SYSTEM VALUE
                VALUES (:id,:owner,'Large ID','large id',100.00,220.00)
            """),
            {"id": large, "owner": api.uid},
        )
        for offset, total in [
            (-30, "90"),
            (-29, "9007199254740993.01"),
            (-5, None),
            (0, "99.99"),
            (1, "100.00"),
        ]:
            await seed(conn, api.uid, first, TODAY + timedelta(days=offset), total)
        await seed(conn, api.uid, closed, TODAY, "12.00")
        await seed(conn, api.other_uid, foreign, TODAY, "77.10")
    await close(api, str(closed))

    response = await api.client.get(URL)
    assert_private(response)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "start_day": "2026-10-28",
        "end_day": "2026-11-26",
        "portfolios": [
            {
                "portfolio_id": str(first),
                "points": [
                    {
                        "utc_day": "2026-10-28",
                        "captured_at": "2026-10-28T22:15:00Z",
                        "total_value": "9007199254740993.01",
                        "valuation_complete": True,
                    },
                    {
                        "utc_day": "2026-11-21",
                        "captured_at": "2026-11-21T22:15:00Z",
                        "total_value": None,
                        "valuation_complete": False,
                    },
                    {
                        "utc_day": "2026-11-26",
                        "captured_at": "2026-11-26T22:15:00Z",
                        "total_value": "99.99",
                        "valuation_complete": True,
                    },
                ],
            },
            {"portfolio_id": str(large), "points": []},
        ],
    }
    filtered = await api.client.get(URL, params={"owner_id": api.other_uid, "limit": 1})
    assert filtered.json() == response.json()
    other = await api.other.get(URL)
    assert [item["portfolio_id"] for item in other.json()["portfolios"]] == [str(foreign)]
    assert other.json()["portfolios"][0]["points"][0]["total_value"] == "77.10"


async def test_close_commits_between_hydration_and_final_history_authority(
    management_api, monkeypatch
):
    api = management_api
    root = await create(api, "Last book")
    async with api.migrator.begin() as conn:
        await seed(conn, api.uid, root, datetime.now(UTC).date(), "10000.00")
    hydrated = asyncio.Event()
    finish = asyncio.Event()
    fence = history.fence_owned_active_portfolios

    async def wait_before_final_fence(db, owner_id, portfolios):
        assert portfolios == [root]
        hydrated.set()
        await finish.wait()
        await fence(db, owner_id, portfolios)

    monkeypatch.setattr(history, "fence_owned_active_portfolios", wait_before_final_fence)
    task = asyncio.create_task(api.client.get(URL))
    try:
        await asyncio.wait_for(hydrated.wait(), 5)
        await close(api, str(root))
        finish.set()
        response = await asyncio.wait_for(task, 5)
    finally:
        finish.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert_private(response)
    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "portfolio_unavailable"}}


@pytest.mark.parametrize("revision", ["0027", "0032"])
async def test_predecessor_admission_preserves_exact_daily_and_current_wire(
    authority, scratch_database, settings, monkeypatch, revision
):
    restricted, _, _ = authority
    admin, migrator = scratch_database
    await run_migration(migrator, revision)
    async with admin.begin() as conn:
        await install_runtime_grants_for_revision(conn, revision)
    uid = await owner(migrator)
    async with migrator.begin() as conn:
        sid = await conn.scalar(
            text("INSERT INTO auth_sessions(user_id) VALUES (:uid) RETURNING id"), {"uid": uid}
        )
    config = settings.model_copy(
        update={
            "database_url": restricted.url.set(database=admin.url.database).render_as_string(
                hide_password=False
            )
        }
    )
    app = create_app(config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as client,
    ):
        client.cookies.set("bj_access", create_access_token(uid, sid, config.jwt_secret))
        client.cookies.set("bj_csrf", "test-csrf")
        response = await post(None, "Predecessor", client=client)
        assert response.status_code == 201, response.text
        root = response.json()["id"]
        if revision == "0032":

            class FixedClock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return VALUED

            monkeypatch.setattr(history, "datetime", FixedClock)
            assert await record(admin, uid, int(root))
            daily = await client.get(URL)
            assert_private(daily)
            assert daily.status_code == 200 and daily.json() == {
                "start_day": "2026-11-11",
                "end_day": "2026-12-10",
                "portfolios": [
                    {
                        "portfolio_id": root,
                        "points": [
                            {
                                "utc_day": "2026-12-10",
                                "captured_at": "2026-12-10T22:15:00Z",
                                "total_value": "10000.00",
                                "valuation_complete": True,
                            }
                        ],
                    }
                ],
            }
        else:
            failed = await client.get(URL)
            assert_private(failed)
            assert failed.status_code == 503 and failed.json() == {
                "detail": {"code": "service_unavailable"}
            }
        overview = await client.get("/api/v2/portfolios/overview")
        current = await client.get(f"/api/v2/portfolios/{root}")
        orders = await client.get(f"/api/v2/portfolios/{root}/holdings/BTC")
        assert overview.status_code == current.status_code == orders.status_code == 200
        assert overview.json()[0]["total_value"] == current.json()["total_value"] == "10000.00"
