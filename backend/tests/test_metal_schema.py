import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.models.metal import MetalFillFacts, MetalObservation, MetalSourceReview
from app.models.price import Coin
from app.models.trade import Holding, Trade
from app.models.user import Account
from tests.portfolio_fixtures import seed_portfolio_world
from tests.test_migrations import retained_migration_db as retained_migration_db
from tests.test_migrations import run_test_migration, test_migration_url

AUTHORED_AT = datetime(2026, 12, 9, tzinfo=UTC)
PUBLISHED_AT = AUTHORED_AT + timedelta(days=1, minutes=15)
SOURCE = {
    "source": "worldspotrate",
    "basis": "utc_daily_composite_close",
    "terms_url": "https://worldspotrate.com/data/",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "attribution": "WorldSpotRate and CC BY 4.0",
}


async def _seed_ledger(conn: AsyncConnection, *, price: Decimal) -> tuple[int, int, int, int]:
    world = await seed_portfolio_world(conn)
    coin = await conn.scalar(
        insert(Coin)
        .values(symbol="XAU", name="Gold", asset_class="metal", sort_order=0)
        .returning(Coin.id)
    )
    await conn.execute(
        insert(MetalSourceReview).values(
            revision=1,
            digest="a" * 64,
            endpoint="https://worldspotrate.com/api/data/metals-daily.csv",
            reviewed_at=AUTHORED_AT,
            valid_until=AUTHORED_AT + timedelta(days=30),
            withdrawn=False,
            scopes={"XAU": {}, "XAG": {}, "XPT": {}},
            **SOURCE,
        )
    )
    observation = await conn.scalar(
        insert(MetalObservation)
        .values(
            coin_id=coin,
            price_date=AUTHORED_AT.date(),
            price=price,
            observed_at=AUTHORED_AT,
            published_at=PUBLISHED_AT,
            next_publication_at=AUTHORED_AT + timedelta(days=2),
            valid_until=AUTHORED_AT + timedelta(hours=52),
            review_revision=1,
            **SOURCE,
        )
        .returning(MetalObservation.id)
    )
    assert coin is not None and observation is not None
    return world.owner, world.first, coin, observation


async def _trade(
    conn: AsyncConnection,
    ledger: tuple[int, int, int, int],
    *,
    price: Decimal,
    cents: Decimal,
    facts: bool = True,
) -> int:
    user, book, coin, observation = ledger
    before = await conn.scalar(select(Account.cash).where(Account.id == book))
    assert before is not None
    after = before - cents
    trade = await conn.scalar(
        insert(Trade)
        .values(
            user_id=user,
            portfolio_id=book,
            coin_id=coin,
            side="buy",
            input_kind="quantity",
            input_value=Decimal("0.001"),
            quantity=Decimal("0.001"),
            mid_price=price,
            exec_price=price,
            price_as_of=AUTHORED_AT,
            created_at=PUBLISHED_AT + timedelta(minutes=3),
            fee=Decimal(0),
            cash_delta=-cents,
            cash_after=after,
            idempotency_key=uuid4(),
        )
        .returning(Trade.id)
    )
    assert trade is not None
    if facts:
        await conn.execute(
            insert(MetalFillFacts).values(
                trade_id=trade,
                portfolio_id=book,
                coin_id=coin,
                user_id=user,
                observation_id=observation,
                confirmation_digest="b" * 64,
                executed_at=PUBLISHED_AT + timedelta(minutes=3),
                cash_before=before,
                cash_after=after,
                quantity_before=Decimal(0),
                quantity_after=Decimal("0.001"),
                basis_before=Decimal(0),
                basis_after=cents,
            )
        )
    await conn.execute(update(Account).where(Account.id == book).values(cash=after))
    await conn.execute(
        insert(Holding).values(
            portfolio_id=book,
            user_id=user,
            coin_id=coin,
            quantity=Decimal("0.001"),
            cost_basis=cents,
        )
    )
    return trade


@pytest.mark.parametrize("price", [Decimal("15"), Decimal("25")])
async def test_ledger_demands_exact_immutable_evidence_and_rounds_ties_even(
    retained_migration_db: AsyncEngine, price: Decimal
) -> None:
    await asyncio.to_thread(run_test_migration, "0032")
    db = create_async_engine(test_migration_url())
    try:
        async with db.begin() as conn:
            ledger = await _seed_ledger(conn, price=price)
        with pytest.raises(DBAPIError, match="metal fill integrity rejected"):
            async with db.begin() as conn:
                await _trade(conn, ledger, price=price, cents=Decimal("0.02"), facts=False)
        with pytest.raises(DBAPIError, match="metal fill cash mismatch"):
            async with db.begin() as conn:
                await _trade(conn, ledger, price=price, cents=Decimal("0.03"))
        async with db.begin() as conn:
            trade = await _trade(conn, ledger, price=price, cents=Decimal("0.02"))
        async with db.connect() as conn:
            assert await conn.scalar(select(Trade.cash_delta).where(Trade.id == trade)) == Decimal(
                "-0.02"
            )
        with pytest.raises(DBAPIError, match="metal evidence is immutable"):
            async with db.begin() as conn:
                await conn.execute(update(MetalFillFacts).values(cash_after=Decimal("10000")))
        with pytest.raises(
            DBAPIError, match="immutable dividend accounting|metal records are immutable"
        ):
            async with db.begin() as conn:
                await conn.execute(update(Trade).where(Trade.id == trade).values(fee=Decimal(0)))
    finally:
        await db.dispose()


async def test_ledger_refuses_excess_precision_and_metal_downgrade(
    retained_migration_db: AsyncEngine,
) -> None:
    await asyncio.to_thread(run_test_migration, "0032")
    db = create_async_engine(test_migration_url())
    try:
        with pytest.raises(DBAPIError, match="ck_metal_observations_exact_price"):
            async with db.begin() as conn:
                await _seed_ledger(conn, price=Decimal("2500.000000001"))
        async with db.begin() as conn:
            await _seed_ledger(conn, price=Decimal("2500.00000001"))
        with pytest.raises(RuntimeError, match="Metal trading migration is irreversible"):
            await asyncio.to_thread(run_test_migration, "0031", down=True)
        async with db.connect() as conn:
            assert (
                await conn.scalar(text("SELECT version_num FROM public.alembic_version")) == "0032"
            )
            assert await conn.scalar(select(MetalObservation.price)) == Decimal("2500.00000001")
    finally:
        await db.dispose()
