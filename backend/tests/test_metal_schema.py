import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.db import metal_bootstrap
from app.db.metal_bootstrap import (
    METAL_ROSTER,
    MetalReviewInput,
    apply_metal_source_review,
    enroll_metal_roster,
)
from app.db.portfolio_bootstrap import (
    ACL_0031_SHA256,
    ACL_0032_SHA256,
    ACL_0033_SHA256,
    ACL_SQL,
    CATALOGUE_0023_SQL,
    CATALOGUE_0032_SHA256,
    DEFAULT_ACL_0023_SHA256,
    DEFAULT_ACL_0023_SQL,
)
from app.db.portfolio_migrate import require_migrator
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.bond import BondFillFacts, BondInputVersion
from app.models.bond_payment import BondContractHead, BondObligation, BondPaymentReceipt
from app.models.metal import MetalFillFacts, MetalObservation, MetalSourceReview
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.price import Coin
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.services.metal_qualification import REQUIRED_RECEIPT_FIELDS, REQUIRED_USES
from tests.portfolio_fixtures import (
    economic_snapshot,
    seed_owned_crypto_trade,
    seed_portfolio_world,
)
from tests.test_bond_payment_schema import _book_fixture_fill, _obligation, _review
from tests.test_bond_schema import _seed_input
from tests.test_migrations import (
    install_runtime_grants_for_revision,
    run_test_migration,
    test_migration_url,
)
from tests.test_migrations import retained_migration_db as retained_migration_db

AUTHORED_AT = datetime(2026, 12, 9, tzinfo=UTC)
PUBLISHED_AT = AUTHORED_AT + timedelta(days=1, minutes=15)
ROLE_BOOTSTRAP = Path(__file__).resolve().parents[2] / "deploy/db/bootstrap-roles.sql"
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


def _review_packet(revision: int, *, withdrawn: bool = False) -> MetalReviewInput:
    scopes = {
        symbol: {
            "terms_revision": "Synthetic daily terms",
            "purposes": REQUIRED_USES,
            "receipt_fields": REQUIRED_RECEIPT_FIELDS | {"price_date"},
            "retention_conditions": "Keep source notice with isolated receipt",
            "retirement_terms": "Keep already accepted observation evidence",
        }
        for symbol in METAL_ROSTER
    }
    return MetalReviewInput(
        revision=revision,
        source="worldspotrate",
        endpoint="https://worldspotrate.com/api/data/metals-daily.csv",
        basis="utc_daily_composite_close",
        terms_url="https://worldspotrate.com/data/",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        reviewed_at=AUTHORED_AT,
        valid_until=AUTHORED_AT + timedelta(days=30),
        withdrawn=withdrawn,
        scopes=scopes,
    )


@pytest.mark.parametrize("revision", ["0032", "0033"])
async def test_checked_roster_and_source_review_are_repeatable_and_scoped(
    retained_migration_db: AsyncEngine,
    revision: str,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, revision)
    async with db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        with pytest.raises(SchemaAdmissionError, match="incompatible_authority"):
            await require_schema(conn, consumer="metal")
    migrator = create_async_engine(test_migration_url())
    try:
        review = _review_packet(1)
        async with migrator.begin() as conn:
            assert await require_migrator(conn) == revision
            assert not (
                await conn.execute(select(Coin.id).where(Coin.asset_class == "metal"))
            ).all()
            await enroll_metal_roster(conn)
            before = (
                await conn.execute(select(Coin.id, Coin.symbol).where(Coin.asset_class == "metal"))
            ).all()
            await enroll_metal_roster(conn)
            assert (
                await conn.execute(select(Coin.id, Coin.symbol).where(Coin.asset_class == "metal"))
            ).all() == before
            assert dict((symbol, coin) for coin, symbol in before).keys() == METAL_ROSTER.keys()
            await apply_metal_source_review(conn, review, now=PUBLISHED_AT)
            await apply_metal_source_review(conn, review, now=review.valid_until)
            assert await conn.scalar(select(MetalSourceReview.revision)) == 1
            with pytest.raises(ValueError, match="revision is stale or already used"):
                await apply_metal_source_review(
                    conn, _review_packet(1, withdrawn=True), now=PUBLISHED_AT
                )
            with pytest.raises(ValueError, match="outside its approval interval"):
                await apply_metal_source_review(conn, _review_packet(2), now=review.valid_until)
            await apply_metal_source_review(
                conn, _review_packet(2, withdrawn=True), now=PUBLISHED_AT
            )
            assert (
                await conn.execute(
                    select(MetalSourceReview.revision, MetalSourceReview.withdrawn).order_by(
                        MetalSourceReview.revision
                    )
                )
            ).all() == [(1, False), (2, True)]

        # Exercise the new role section from the checked Compose grant file.
        body = await asyncio.to_thread(ROLE_BOOTSTRAP.read_text)
        start = body.index("DO $closure_grants$")
        end = body.index("END $closure_grants$;", start) + len("END $closure_grants$;")
        async with db.begin() as conn:
            driver = (await conn.get_raw_connection()).driver_connection
            await driver.execute(body[start:end])
            assert (
                await conn.scalar(text(ACL_SQL))
                == {"0032": ACL_0032_SHA256, "0033": ACL_0033_SHA256}[revision]
            )
            assert await conn.scalar(text(DEFAULT_ACL_0023_SQL)) == DEFAULT_ACL_0023_SHA256
            assert (
                await conn.execute(
                    text("""
                SELECT has_table_privilege('birja_app','metal_source_reviews','SELECT'),
                       has_table_privilege('birja_app','metal_fill_facts','INSERT'),
                       has_table_privilege('birja_app','metal_observations','INSERT'),
                       has_table_privilege('birja_scheduler','metal_observations','INSERT'),
                       has_table_privilege('birja_scheduler','metal_fill_facts','INSERT'),
                       has_table_privilege('birja_scheduler','coins','INSERT'),
                       has_column_privilege('birja_scheduler','metal_collection_slots','state','UPDATE'),
                       has_column_privilege('birja_scheduler','metal_collection_slots','slot','UPDATE')
            """)
                )
            ).one() == (True, True, False, True, False, False, True, False)
            await conn.execute(text("SET LOCAL ROLE birja_app"))
            assert await require_schema(conn, consumer="metal") == revision
            with pytest.raises(ValueError, match="authenticated metal-schema migrator"):
                await enroll_metal_roster(conn)
    finally:
        await migrator.dispose()


@pytest.mark.parametrize("revision", ["0032", "0033"])
async def test_checked_source_review_command_uses_the_authenticated_migrator(
    retained_migration_db: AsyncEngine, tmp_path: Path, revision: str
) -> None:
    await asyncio.to_thread(run_test_migration, revision)
    async with retained_migration_db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
    migrator = create_async_engine(test_migration_url())
    now = datetime.now(UTC)
    packet = _review_packet(1).model_copy(
        update={"reviewed_at": now - timedelta(minutes=1), "valid_until": now + timedelta(days=1)}
    )
    path = tmp_path / "source-review.json"
    await asyncio.to_thread(path.write_text, packet.model_dump_json())
    settings = SimpleNamespace(
        env="dev", database_url="postgresql+asyncpg://birja_migrator:fixture@postgres:5432/birja"
    )
    try:
        async with migrator.begin() as conn:
            await enroll_metal_roster(conn)
        # Match the checked Compose shape, then route only this test's
        # connection to its owned disposable database.
        with (
            patch.object(metal_bootstrap, "get_settings", return_value=settings),
            patch.object(metal_bootstrap, "database_connect_args", return_value={}),
            patch.object(metal_bootstrap, "create_async_engine", return_value=migrator),
        ):
            await metal_bootstrap._activate(path)
        async with migrator.connect() as conn:
            assert await conn.scalar(select(MetalSourceReview.revision)) == 1
    finally:
        await migrator.dispose()


async def test_checked_current_authority_refuses_partial_metal_daily_grants(
    retained_migration_db: AsyncEngine,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0033")
    async with db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await install_runtime_grants_for_revision(conn, "0033")
        await conn.execute(
            text("REVOKE SELECT ON public.portfolio_daily_metal_values FROM birja_app")
        )
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.connect() as conn:
            with pytest.raises(ValueError, match="Unrecognized current or retained migration"):
                await require_migrator(conn)
        async with db.connect() as conn:
            with pytest.raises(SchemaAdmissionError, match="incompatible_authority"):
                await require_schema(conn, consumer="metal_daily")
        async with db.connect() as conn:
            with pytest.raises(DBAPIError, match="unexpected closure privileges or defaults"):
                await install_runtime_grants_for_revision(conn, "0033")
    finally:
        await migrator.dispose()


_RETAINED_TABLES = (
    BondContractHead,
    BondInputVersion,
    BondFillFacts,
    BondObligation,
    BondPaymentReceipt,
    PortfolioDailyValue,
)


async def _retained_rows(conn: AsyncConnection) -> list:
    return [(await conn.execute(select(model.__table__))).all() for model in _RETAINED_TABLES]


async def test_populated_0031_upgrade_preserves_ledger_payments_and_authority(
    retained_migration_db: AsyncEngine,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0031")
    async with db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await install_runtime_grants_for_revision(conn, "0031")
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            assert await require_migrator(conn) == "0031"
            assert await conn.scalar(text(ACL_SQL)) == ACL_0031_SHA256
            with pytest.raises(SchemaAdmissionError, match="incompatible_schema"):
                await require_schema(conn, consumer="metal")
            world = await seed_portfolio_world(conn)
            await seed_owned_crypto_trade(conn, world, world.first)
            now = datetime.now(UTC)
            launch = await conn.scalar(
                text("SELECT (clock_timestamp() AT TIME ZONE 'America/New_York')::date")
            )
            await conn.execute(
                text("SELECT public.bind_stock_dividend_launch(:day)"), {"day": launch}
            )
            identity = await _seed_input(conn, suffix="33", now=now)
            _, issue, _ = identity
            review = await _review(conn, issue, now)
            await conn.execute(
                insert(BondContractHead).values(
                    issue_id=issue,
                    review_id=review,
                    changed_at=now,
                )
            )
            due = now - timedelta(days=1)
            await _obligation(conn, issue, review, due)
            await _obligation(conn, issue, review, due, kind="principal", coupon_percent=None)
            cash = await conn.scalar(select(Account.cash).where(Account.id == world.first))
            assert cash is not None
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=0,
                after=100,
                cash_before=cash,
                at=due - timedelta(days=2),
            )
            root = {"issue": issue, "book": world.first}
        async with db.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE birja_scheduler"))
            assert (
                await conn.execute(
                    text(
                        "SELECT disposition, kind, amount "
                        "FROM public.apply_bond_payments(:issue,:book)"
                    ),
                    root,
                )
            ).all() == [
                ("posted", "coupon", Decimal("2.12")),
                ("posted", "principal", Decimal("100.00")),
            ]
        async with migrator.begin() as conn:
            captured = due.replace(hour=22, minute=0, second=0, microsecond=0)
            await conn.execute(
                insert(PortfolioDailyValue).values(
                    portfolio_id=world.first,
                    user_id=world.owner,
                    utc_day=captured.date(),
                    captured_at=captured,
                    starting_cash=Decimal("10000"),
                    total_value=Decimal("1005.00"),
                    valuation_complete=True,
                )
            )
            before = await economic_snapshot(conn), await _retained_rows(conn)
        await asyncio.to_thread(run_test_migration, "0032")
        async with migrator.begin() as conn:
            assert await require_migrator(conn) == "0032"
            assert await conn.scalar(text(CATALOGUE_0023_SQL)) == CATALOGUE_0032_SHA256
            assert await conn.scalar(text(ACL_SQL)) == ACL_0031_SHA256
            await enroll_metal_roster(conn)
            assert (await economic_snapshot(conn), await _retained_rows(conn)) == before
            assert (
                await conn.scalar(text("SELECT launch_date FROM stock_dividend_launch_policy"))
                == launch
            )
        async with db.begin() as conn:
            await install_runtime_grants_for_revision(conn, "0032")
            await conn.execute(text("SET LOCAL ROLE birja_scheduler"))
            assert await require_schema(conn, consumer="bond_payment") == "0032"
            assert await require_schema(conn, consumer="portfolio_daily") == "0032"
    finally:
        await migrator.dispose()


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
