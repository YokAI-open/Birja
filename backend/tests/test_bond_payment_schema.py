import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.models.bond import BondInputVersion
from app.models.bond_payment import BondContractHead, BondContractReview, BondObligation
from tests.portfolio_fixtures import (
    economic_snapshot,
    seed_owned_crypto_trade,
    seed_portfolio_world,
)
from tests.test_bond_schema import _seed_input
from tests.test_migrations import retained_migration_db as retained_migration_db
from tests.test_migrations import run_test_migration, test_migration_url


async def _review(conn: AsyncConnection, issue_id: int, now: datetime) -> int:
    return (
        await conn.execute(
            insert(BondContractReview)
            .values(
                issue_id=issue_id,
                terms_revision="a" * 64,
                schedule_fingerprint="b" * 64,
                source_id="reviewed-synthetic-contract",
                source_version="1",
                source_digest="c" * 64,
                review_scope="test-settlement",
                verified_at=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
                payload={},
                evidence={},
            )
            .returning(BondContractReview.id)
        )
    ).scalar_one()


async def _obligation(
    conn: AsyncConnection, issue_id: int, review_id: int, payable_at: datetime, **changes: object
) -> int:
    values = dict(
        issue_id=issue_id,
        review_id=review_id,
        kind="coupon",
        nominal_on=payable_at.date(),
        due_on=payable_at.date(),
        cutoff_at=payable_at - timedelta(days=1),
        payable_at=payable_at,
        coupon_percent=Decimal("4.25"),
    )
    values.update(changes)
    return (
        await conn.execute(insert(BondObligation).values(**values).returning(BondObligation.id))
    ).scalar_one()


async def test_0031_schema_contract(retained_migration_db: AsyncEngine) -> None:
    await asyncio.to_thread(run_test_migration, "0031")
    migrator = create_async_engine(test_migration_url())
    now = datetime.now(UTC)
    try:
        async with migrator.begin() as conn:
            assert (
                await conn.scalar(text("SELECT version_num FROM public.alembic_version")) == "0031"
            )
            for name in (
                "bond_contract_reviews",
                "bond_contract_heads",
                "bond_obligations",
                "bond_payment_receipts",
            ):
                assert await conn.scalar(text("SELECT to_regclass(:name)"), {"name": name}) == name
            _, issue, _ = await _seed_input(conn, suffix="1", now=now)
            _, other_issue, _ = await _seed_input(conn, suffix="2", now=now)
            review = await _review(conn, issue, now)
            renewal = await _review(conn, issue, now + timedelta(hours=1))
            await conn.execute(
                insert(BondContractHead).values(
                    issue_id=issue,
                    review_id=review,
                    changed_at=now,
                )
            )
            await _obligation(conn, issue, review, now)
            await _obligation(conn, issue, review, now, kind="principal", coupon_percent=None)
            for identity, approved, payable, changes, constraint in (
                (issue, renewal, now, {}, "uq_bond_obligations_slot"),
                (other_issue, review, now, {}, "fk_bond_obligations_review"),
                (
                    issue,
                    review,
                    now + timedelta(days=1),
                    {
                        "cutoff_at": now + timedelta(days=2),
                    },
                    "ck_bond_obligations_dates",
                ),
                (
                    issue,
                    review,
                    now + timedelta(days=1),
                    {
                        "coupon_percent": Decimal("NaN"),
                    },
                    "ck_bond_obligations_rate",
                ),
                (
                    issue,
                    renewal,
                    now + timedelta(days=1),
                    {
                        "kind": "principal",
                        "coupon_percent": None,
                    },
                    "uq_bond_obligations_principal",
                ),
            ):
                with pytest.raises(IntegrityError, match=constraint):
                    async with conn.begin_nested():
                        await _obligation(conn, identity, approved, payable, **changes)
    finally:
        await migrator.dispose()


async def test_populated_0030_upgrade(retained_migration_db: AsyncEngine) -> None:
    await asyncio.to_thread(run_test_migration, "0030")
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            world = await seed_portfolio_world(conn)
            await seed_owned_crypto_trade(conn, world, world.first)
            await _seed_input(conn, suffix="1", now=datetime.now(UTC))
            before = await economic_snapshot(conn)
            bond_inputs = (await conn.execute(select(BondInputVersion.__table__))).all()
        await asyncio.to_thread(run_test_migration, "0031")
        async with migrator.connect() as conn:
            assert await economic_snapshot(conn) == before
            assert (await conn.execute(select(BondInputVersion.__table__))).all() == bond_inputs
    finally:
        await migrator.dispose()
