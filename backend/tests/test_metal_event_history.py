"""Reconcile actual owned metal fills through mixed History on PostgreSQL."""

from datetime import timedelta
from uuid import uuid4

import httpx
from sqlalchemy import event, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.metal_bootstrap import enroll_metal_roster
from app.main import create_app
from app.models.metal import MetalFillFacts
from app.models.trade import Trade
from app.models.user import User
from app.services import event_history, metal_markets
from app.services.portfolio_closure import ClosureIntent, close_owned_portfolio
from app.services.portfolios import OwnedActivePortfolio
from app.tasks.metal_scheduler import run_metal_cycle
from tests.helpers import OutboxSender, sign_in, unique_email
from tests.test_bond_payments import bond_book as bond_book
from tests.test_metal_daily import DAY, RECEIVED, daily_body, stream_response
from tests.test_metal_markets_api import _publish
from tests.test_metal_scheduler import ControlledClock, MetalDatastores
from tests.test_metal_trading import _order, _send
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database
from tests.test_portfolio_scoped_history import crypto_fill


def _role_engine(admin, role):
    engine = create_async_engine(admin.url)

    @event.listens_for(engine.sync_engine, "begin")
    def assume_role(conn):
        conn.exec_driver_sql(f"SET LOCAL ROLE {role}")

    return engine


async def _place(factory, root, settings, *, side="buy", symbol="XAU"):
    _, order = await _order(factory, root, settings, side=side, symbol=symbol)
    receipt, created = await _send(factory, root, settings, order, symbol)
    assert created
    return receipt


async def _retained(factory, root):
    async with factory() as db:
        rows = await db.execute(
            select(Trade.__table__, MetalFillFacts.__table__)
            .join(MetalFillFacts, MetalFillFacts.trade_id == Trade.id)
            .where(Trade.portfolio_id == root.portfolio_id, Trade.user_id == root.user_id)
            .order_by(Trade.id)
        )
        return rows.tuples().all()


async def _page(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    return response.json()


async def test_retained_metal_history_integrates_with_older_owned_pages(
    bond_book, scratch_database, settings, monkeypatch
):
    admin, migrator = scratch_database
    await run_migration(migrator, "0032")
    await authorize_dev(admin, "0032")
    async with migrator.begin() as conn:
        await enroll_metal_roster(conn)

    world = bond_book.world
    root = OwnedActivePortfolio(world.sibling, world.owner)
    sibling = OwnedActivePortfolio(world.first, world.owner)
    foreign = OwnedActivePortfolio(world.foreign, world.foreign_owner)
    path = f"/api/v2/portfolios/{root.portfolio_id}/event-history"
    sibling_path = f"/api/v2/portfolios/{sibling.portfolio_id}/event-history"
    foreign_path = f"/api/v2/portfolios/{foreign.portfolio_id}/event-history"
    application = _role_engine(admin, "birja_app")
    scheduler = _role_engine(admin, "birja_scheduler")
    reader = async_sessionmaker(application, expire_on_commit=False)
    owner_store = async_sessionmaker(admin)
    metal_db = MetalDatastores(admin, migrator, async_sessionmaker(scheduler))
    clock = ControlledClock()
    monkeypatch.setattr(metal_markets, "metal_clock", clock)

    try:
        await metal_db.review(1)
        await _publish(metal_db)
        buys = [await _place(reader, root, settings) for _ in range(3)]
        sell = await _place(reader, root, settings, side="sell")
        sibling_fill = await _place(reader, sibling, settings, symbol="XAG")
        foreign_fill = await _place(reader, foreign, settings, symbol="XPT")
        before = await _retained(owner_store, root)
        assert len(before) == 4
        target = {"portfolio_id": root.portfolio_id, "user_id": root.user_id}
        tied_crypto = await crypto_fill(owner_store, target, RECEIVED)
        newer_crypto = await crypto_fill(owner_store, target, RECEIVED + timedelta(seconds=1))
        owner_email, foreign_email = unique_email("strategies"), unique_email("foreign")
        async with owner_store.begin() as db:
            for user, email in ((world.owner, owner_email), (world.foreign_owner, foreign_email)):
                await db.execute(update(User).where(User.id == user).values(email=email))

        app = create_app(
            settings.model_copy(
                update={"database_url": admin.url.render_as_string(hide_password=False)}
            )
        )
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="https://test") as client,
            httpx.AsyncClient(transport=transport, base_url="https://test") as other,
        ):
            outbox = OutboxSender()
            app.state.email_sender = outbox
            anonymous = await client.get(path, params={"asset": "metal"})
            assert anonymous.status_code == 401 and anonymous.headers["cache-control"] == "no-store"
            await sign_in(client, outbox, owner_email)
            await sign_in(other, outbox, foreign_email)
            app.state.sessionmaker = reader

            old_page = await _page(client, path, limit=1, asset="crypto")
            assert [row["id"] for row in old_page["items"]] == [f"trade:{newer_crypto}"]
            old_mixed = await _page(client, path, limit=1)
            old_boundary = event_history.decode_cursor(
                old_mixed["next_cursor"],
                expected_portfolio_id=root.portfolio_id,
                include_bonds=True,
            )
            assert old_boundary.kind_rank in event_history.LEGACY_RANKS
            assert (await _page(client, path, asset="metal")) == {"items": [], "next_cursor": None}
            metal_only = event_history.MetalEventHistoryFilters(asset="metal")
            metal_boundary = event_history.encode_cursor(
                event_history.EventHistoryCursor(
                    RECEIVED, 8, int(sell.trade_id), root.portfolio_id, metal_only
                ),
                include_metals=True,
            )
            assert (
                await client.get(path, params={"asset": "metal", "cursor": metal_boundary})
            ).status_code == 422

            await run_migration(migrator, "0033")
            await authorize_dev(admin, "0033")

            first = await _page(client, path, limit=1, asset="metal")
            (row,) = first["items"]
            assert row == {
                "id": f"metal_trade:{sell.trade_id}",
                "kind": "metal_trade",
                "asset_type": "metal",
                "symbol": "XAU",
                "name": sell.name,
                "side": "sell",
                "filled_at": "2026-12-10T00:15:00.000000Z",
                "recorded_at": "2026-12-10T00:15:00.000000Z",
                "quantity": "0.001",
                "cash_delta": "3.83",
                "mark": sell.mark.model_dump(mode="json"),
            }
            assert first["next_cursor"] == metal_boundary
            assert [
                item["cash_delta"]
                for item in (await _page(client, path, asset="metal", activity="buy"))["items"]
            ] == ["-3.83"] * len(buys)
            assert (await _page(client, path, asset="metal", activity="sell"))["items"] == [row]
            for activity in ("dividend", "split", "coupon", "principal"):
                assert await _page(client, path, asset="metal", activity=activity) == {
                    "items": [],
                    "next_cursor": None,
                }

            cursor = old_mixed["next_cursor"]
            pages = old_mixed["items"][:]
            while cursor is not None:
                page = await _page(client, path, cursor=cursor, limit=1)
                pages.extend(page["items"])
                cursor = page["next_cursor"]
            assert pages == (await _page(client, path))["items"]
            assert len(pages) == len({row["id"] for row in pages}) == 7
            assert {item["kind"] for item in pages} == {"bond_trade", "trade", "metal_trade"}
            assert [item["id"] for item in pages if item["recorded_at"] == row["recorded_at"]] == [
                row["id"],
                *(f"metal_trade:{buy.trade_id}" for buy in reversed(buys)),
                f"trade:{tied_crypto}",
            ]
            rest = await _page(client, path, cursor=old_page["next_cursor"], asset="crypto")
            assert [item["id"] for item in rest["items"]] == [f"trade:{tied_crypto}"]
            trade_only = await _page(client, path.removesuffix("/event-history") + "/history")
            assert [item["id"] for item in trade_only["items"]] == [
                str(newer_crypto),
                str(tied_crypto),
            ]

            assert [
                item["id"] for item in (await _page(client, sibling_path, asset="metal"))["items"]
            ] == [f"metal_trade:{sibling_fill.trade_id}"]
            assert [
                item["id"] for item in (await _page(other, foreign_path, asset="metal"))["items"]
            ] == [f"metal_trade:{foreign_fill.trade_id}"]
            wrong_cursor = await client.get(
                sibling_path, params={"asset": "metal", "cursor": metal_boundary}
            )
            assert wrong_cursor.status_code == 422
            for outsider, owner_path in ((other, path), (client, foreign_path)):
                response = await outsider.get(owner_path, params={"asset": "metal"})
                assert response.status_code == 404
                assert response.json()["detail"] == {"code": "portfolio_unavailable"}

            clock.now += timedelta(days=1)
            next_day = daily_body(day=DAY + timedelta(days=1), closes=("3800", "47.15", "1395"))
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: stream_response(next_day))
            ) as fixture:
                collection = await run_metal_cycle(
                    sessionmaker=metal_db.scheduler, http=fixture, clock=clock
                )
            assert collection.accepted == 3
            assert str((await metal_db.marks())["XAU"].id) != row["mark"]["quote_id"]
            assert await _page(client, path, limit=1, asset="metal") == first
            assert await _retained(owner_store, root) == before
            current = await _place(reader, sibling, settings)
            sibling_events = (await _page(client, sibling_path, asset="metal"))["items"]
            assert [item["id"] for item in sibling_events] == [
                f"metal_trade:{current.trade_id}",
                f"metal_trade:{sibling_fill.trade_id}",
            ]
            assert sibling_events[0]["mark"] == current.mark.model_dump(mode="json")
            assert sibling_events[0]["cash_delta"] == "-3.80"

            fence = event_history.validate_portfolio_read

            async def close_before_result(db, portfolio, *, final=False):
                if final and portfolio == root:
                    assert await db.scalar(text("SELECT current_user")) == "birja_app"
                    async with reader() as closure:
                        closed = await close_owned_portfolio(
                            closure,
                            ClosureIntent(root.user_id, root.portfolio_id, uuid4(), "Strategy B"),
                        )
                    assert closed.outcome == "closed"
                await fence(db, portfolio, final=final)

            monkeypatch.setattr(event_history, "validate_portfolio_read", close_before_result)
            closed_response = await client.get(path, params={"asset": "metal"})
            assert closed_response.status_code == 404
            assert closed_response.headers["cache-control"] == "no-store"
            assert closed_response.json()["detail"] == {"code": "portfolio_unavailable"}
            assert await _retained(owner_store, root) == before
    finally:
        await application.dispose()
        await scheduler.dispose()
