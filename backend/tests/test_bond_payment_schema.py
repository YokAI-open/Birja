import asyncio
import hashlib
import json
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.db.portfolio_bootstrap import (
    ACL_0029_SHA256,
    ACL_0030_SHA256,
    ACL_0031_FROM_0030_SHA256,
    ACL_0031_SHA256,
    ACL_SQL,
    CATALOGUE_0023_SQL,
    CATALOGUE_0031_SHA256,
)
from app.db.portfolio_migrate import require_migrator
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.bond import BondFillFacts, BondInputVersion
from app.models.bond_payment import BondContractHead, BondContractReview, BondObligation
from app.models.trade import Holding, Trade
from app.models.user import Account
from tests.portfolio_fixtures import (
    economic_snapshot,
    seed_owned_crypto_trade,
    seed_portfolio_world,
)
from tests.test_bond_schema import _seed_input
from tests.test_dividend_launch_recovery import recovery_module
from tests.test_dividend_launch_recovery import recovery_stack as recovery_stack
from tests.test_dividend_launch_recovery import retained_recovery_source as retained_recovery_source
from tests.test_migrations import (
    install_runtime_grants_for_revision,
    run_test_migration,
    test_migration_url,
)
from tests.test_migrations import retained_migration_db as retained_migration_db


def _capture_recovery_evidence(recovery_stack, output: Path, recovery_source: Path):
    """Measure the producer and one isolated logical clone with no runtime grants."""
    docker, source, project = recovery_stack
    test_migration_url()
    backup = recovery_module("backup-snapshot", recovery_source)
    restore = recovery_module("verify-restore", recovery_source)
    pg = docker + ["exec", "-T", "postgres"]

    def sql(database, statement):
        return restore.call(
            pg + ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "birja_test", "-d", database],
            statement.encode(),
        )

    assert (
        sql("birja_test", "SELECT current_database(), session_user;") == b"birja_test|birja_test\n"
    )
    job = backup.Job(
        {
            "_synthetic": True,
            "state_dir": str(output),
            "source_project": project,
            "source_compose": str(source),
            "password_file": str(output / "unused"),
            "repository": str(output / "local"),
            "docker_binary": docker[0],
            "db_user": "birja_test",
            "db_name": "birja_test",
            "release": "synthetic-0031",
            "timeout_seconds": 60,
            "max_stage_bytes": 32 * 1024 * 1024,
        }
    )
    job.bundle = output / "snapshot"
    job.bundle.mkdir()
    job.start_utc = backup.utc()
    job.data_epoch = int(time.time())
    job.snapshot()
    manifest = json.loads((job.bundle / "manifest.json").read_text())
    dump = (job.bundle / "database.dump").read_bytes()
    assert manifest["archive_sha256"] == hashlib.sha256(dump).hexdigest()

    # A generated identifier inside the verified disposable stack is the only
    # target. Match the retained restore's owner and no-ACL normalization.
    clone = f"bond_manifest_{uuid4().hex}_test"
    sql("birja_test", f"CREATE DATABASE {clone} OWNER birja_migrator TEMPLATE template0;")
    try:
        sql("birja_test", f"REVOKE CONNECT ON DATABASE {clone} FROM PUBLIC;")
        restore.call(
            pg
            + [
                "pg_restore",
                "-U",
                "birja_test",
                "-d",
                clone,
                "--no-owner",
                "--no-acl",
                "--role=birja_migrator",
                "--exit-on-error",
                "--single-transaction",
            ],
            dump,
        )
        sql("birja_test", f"ALTER DATABASE {clone} OWNER TO birja_test;")
        sql(
            clone,
            """
            ALTER SCHEMA public OWNER TO pg_database_owner;
            REVOKE CREATE ON SCHEMA public FROM PUBLIC;
            GRANT USAGE,CREATE ON SCHEMA public TO birja_migrator;
            REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
            ALTER DEFAULT PRIVILEGES FOR ROLE birja_migrator
                REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
        """,
        )
        cloned = json.loads(
            sql(
                clone,
                "SET TIME ZONE 'UTC';\n"
                + backup.schema_guard_sql("0031")
                + backup.manifest_sql("0031"),
            )
        )
        backup.validate_manifest(cloned, quarantined=True)
    finally:
        sql("birja_test", f"DROP DATABASE {clone} WITH (FORCE);")
    return manifest, cloned


async def test_populated_0031_snapshot_retains_launch_bond_and_quarantine_facts(
    retained_migration_db: AsyncEngine,
    recovery_stack,
    retained_recovery_source: Path,
    tmp_path: Path,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0029")
    async with db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await install_runtime_grants_for_revision(conn, "0029")

    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            owner = (
                await conn.execute(
                    text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
                    {"email": f"bond-recovery-{uuid4()}@example.test"},
                )
            ).scalar_one()
            portfolio = (
                await conn.execute(
                    text("SELECT public.initialize_portfolio(:owner)"), {"owner": owner}
                )
            ).scalar_one()
            coin = (
                await conn.execute(text("SELECT id FROM coins WHERE symbol='BTC'"))
            ).scalar_one()
            await conn.execute(
                text("""INSERT INTO trades
                    (portfolio_id,user_id,coin_id,side,input_kind,input_value,quantity,mid_price,
                     price_as_of,exec_price,fee,cash_delta,cash_after,idempotency_key)
                    VALUES (:portfolio,:owner,:coin,'buy','quantity',0.001,0.001,50000,
                            clock_timestamp(),50000,0.25,-50.25,9949.75,:key)"""),
                {"portfolio": portfolio, "owner": owner, "coin": coin, "key": uuid4()},
            )
            await conn.execute(
                text("""INSERT INTO holdings (portfolio_id,user_id,coin_id,quantity,cost_basis)
                         VALUES (:portfolio,:owner,:coin,0.001,50.25)"""),
                {"portfolio": portfolio, "owner": owner, "coin": coin},
            )
            await conn.execute(
                update(Account).where(Account.id == portfolio).values(cash=Decimal("9949.75"))
            )
            launch = (
                await conn.execute(
                    text("""
                SELECT public.bind_stock_dividend_launch(
                    (clock_timestamp() AT TIME ZONE 'America/New_York')::date)
            """)
                )
            ).scalar_one()
            before_upgrade = await economic_snapshot(conn)
        await asyncio.to_thread(run_test_migration, "0031")
        async with db.begin() as conn:
            await install_runtime_grants_for_revision(conn, "0031")
        async with migrator.begin() as conn:
            assert await economic_snapshot(conn) == before_upgrade
            now = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
            identity = await _seed_input(conn, suffix="1", now=now)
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
            await _obligation(conn, issue, review, due, kind="principal", coupon_percent=None)
            cash = (
                await conn.execute(select(Account.cash).where(Account.id == portfolio))
            ).scalar_one()
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=owner,
                portfolio=portfolio,
                before=0,
                after=100,
                cash_before=cash,
                at=due - timedelta(days=2),
            )
        async with db.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE birja_scheduler"))
            assert await require_schema(conn, consumer="bond_payment") == "0031"
            assert (
                await conn.execute(
                    text(
                        "SELECT disposition, amount "
                        "FROM public.apply_bond_payments(:issue,:portfolio)"
                    ),
                    {"issue": issue, "portfolio": portfolio},
                )
            ).one() == ("posted", Decimal("100.00"))

        manifest, cloned = await asyncio.to_thread(
            _capture_recovery_evidence, recovery_stack, tmp_path, retained_recovery_source
        )
        assert manifest["revision"] == "0031"
        assert manifest["dividend_launch_policy"]["launch_date"] == launch.isoformat()
        assert manifest["tables"]["stock_dividend_launch_policy"]["count"] == 1
        assert manifest["tables"]["trades"]["count"] == 2
        assert all(
            manifest["tables"][table]["count"] == 1
            for table in manifest["tables"]
            if table.startswith("bond_")
        )
        assert manifest["closure_contract"]["catalogue"] == CATALOGUE_0031_SHA256
        assert manifest["closure_contract"]["acl"] == ACL_0031_SHA256
        assert cloned["closure_contract"]["acl"] == cloned["closure_contract"]["defaults"]
        for key in ("schema", "identity_state", "tables", "financial", "dividend_launch_policy"):
            assert manifest[key] == cloned[key]

        backup = recovery_module("backup-snapshot", retained_recovery_source)
        incomplete = deepcopy(manifest)
        incomplete["tables"]["bond_payment_receipts"]["count"] = 0
        missing_identity = {
            **manifest,
            "identity_state": [
                row for row in manifest["identity_state"] if row[0] != "bond_obligations"
            ],
        }
        missing_authority = deepcopy(manifest)
        missing_authority["portfolio_authority"]["functions"].pop()
        for invalid in (
            incomplete,
            missing_identity,
            missing_authority,
            {**manifest, "dividend_launch_policy": None},
        ):
            with pytest.raises(ValueError, match="guard"):
                backup.validate_manifest(invalid)
        with pytest.raises(ValueError, match="guard"):
            backup.validate_manifest(manifest, quarantined=True)
        with pytest.raises(ValueError, match="guard"):
            backup.validate_manifest(cloned)
    finally:
        await migrator.dispose()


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
        nominal_on=payable_at.astimezone(ZoneInfo("America/New_York")).date(),
        due_on=payable_at.astimezone(ZoneInfo("America/New_York")).date(),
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


async def _book_fixture_fill(
    conn: AsyncConnection,
    *,
    identity: tuple[int, int, int],
    owner: int,
    portfolio: int,
    before: int,
    after: int,
    cash_before: Decimal,
    at: datetime,
) -> int:
    coin, issue, version = identity
    cash_after = cash_before + before - after
    trade_id = (
        await conn.execute(
            insert(Trade)
            .values(
                portfolio_id=portfolio,
                user_id=owner,
                coin_id=coin,
                side="buy" if before < after else "sell",
                input_kind="quantity",
                input_value=abs(after - before),
                quantity=abs(after - before),
                fee=0,
                mid_price=1,
                exec_price=1,
                cash_delta=cash_after - cash_before,
                cash_after=cash_after,
                price_as_of=at,
                created_at=at,
                idempotency_key=uuid4(),
            )
            .returning(Trade.id)
        )
    ).scalar_one()
    await conn.execute(
        insert(BondFillFacts).values(
            trade_id=trade_id,
            portfolio_id=portfolio,
            coin_id=coin,
            user_id=owner,
            issue_id=issue,
            input_version_id=version,
            confirmation_digest="d" * 64,
            executed_at=at,
            clean_per_100=100,
            accrued_per_100=0,
            dirty_per_100=100,
            cash_before=cash_before,
            cash_after=cash_after,
            face_before=before,
            face_after=after,
            basis_before=before,
            basis_after=after,
        )
    )
    await conn.execute(update(Account).where(Account.id == portfolio).values(cash=cash_after))
    row_id = await conn.scalar(
        select(Holding.id).where(Holding.portfolio_id == portfolio, Holding.coin_id == coin),
    )
    if row_id is None:
        await conn.execute(
            insert(Holding).values(
                portfolio_id=portfolio,
                user_id=owner,
                coin_id=coin,
                quantity=after,
                cost_basis=after,
            )
        )
    else:
        await conn.execute(
            update(Holding)
            .where(Holding.id == row_id)
            .values(
                quantity=after,
                cost_basis=after,
            )
        )
    return trade_id


async def test_eligibility_retained_strict_cutoff_and_rounding(
    retained_migration_db: AsyncEngine,
) -> None:
    await asyncio.to_thread(run_test_migration, "0031")
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            now = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
            cutoff = now - timedelta(hours=2)
            world = await seed_portfolio_world(conn)
            identity = await _seed_input(conn, suffix="1", now=now)
            _, issue, _ = identity
            review = await _review(conn, issue, now)
            await conn.execute(
                insert(BondContractHead).values(
                    issue_id=issue,
                    review_id=review,
                    changed_at=now,
                )
            )
            due = now - timedelta(hours=1)
            first = await _obligation(conn, issue, review, due, cutoff_at=cutoff)
            second = await _obligation(
                conn,
                issue,
                review,
                due - timedelta(days=1),
                cutoff_at=cutoff - timedelta(days=1),
                coupon_percent=Decimal("4.27"),
            )
            cash = Decimal("1234.56")
            older = cutoff - timedelta(days=2)
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=0,
                after=50,
                cash_before=cash,
                at=older,
            )
            winner = await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=50,
                after=100,
                cash_before=cash - 50,
                at=older,
            )
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=100,
                after=0,
                cash_before=cash - 100,
                at=cutoff,
            )
        async with migrator.begin() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT obligation_id,status,amount,cutoff_fill_id "
                        "FROM public.bond_payment_entitlements(ARRAY[:portfolio]::bigint[], :at) "
                        "ORDER BY due_on"
                    ),
                    {"portfolio": world.first, "at": now},
                )
            ).all()
            assert rows == [
                (second, "pending", Decimal("2.14"), winner),
                (first, "pending", Decimal("2.12"), winner),
            ]
            candidates = (
                await conn.execute(
                    text(
                        "SELECT issue_id,portfolio_id FROM "
                        "public.bond_payment_candidates(NULL,NULL,NULL,100)"
                    )
                )
            ).all()
            assert candidates == [(issue, world.first)]
            applied = (
                await conn.execute(
                    text(
                        "SELECT disposition, amount "
                        "FROM public.apply_bond_payments(:issue,:portfolio)"
                    ),
                    {"issue": issue, "portfolio": world.first},
                )
            ).all()
            assert applied == [("posted", Decimal("2.14")), ("posted", Decimal("2.12"))]
            assert await conn.scalar(select(Account.cash).where(Account.id == world.first)) == (
                cash + Decimal("4.26")
            )
    finally:
        await migrator.dispose()


async def test_apply_co_due_atomic_and_concurrent_prior_receipts(
    retained_migration_db: AsyncEngine,
) -> None:
    await asyncio.to_thread(run_test_migration, "0031")
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            now = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
            world = await seed_portfolio_world(conn)
            identity = await _seed_input(conn, suffix="1", now=now)
            coin, issue, _ = identity
            review = await _review(conn, issue, now)
            due = now - timedelta(hours=1)
            await conn.execute(
                insert(BondContractHead).values(
                    issue_id=issue,
                    review_id=review,
                    changed_at=now,
                )
            )
            await _obligation(conn, issue, review, due)
            await _obligation(
                conn,
                issue,
                review,
                due,
                kind="principal",
                coupon_percent=None,
            )
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=0,
                after=100,
                cash_before=Decimal("1234.56"),
                at=due - timedelta(days=2),
            )

        async def apply() -> list[tuple[str, int, str, Decimal]]:
            async with migrator.begin() as conn:
                return [
                    tuple(row)
                    for row in (
                        await conn.execute(
                            text(
                                "SELECT disposition,receipt_id,kind,amount "
                                "FROM public.apply_bond_payments(:issue,:portfolio)"
                            ),
                            {"issue": issue, "portfolio": world.first},
                        )
                    ).all()
                ]

        results = await asyncio.gather(apply(), apply())
        assert sorted(rows[0][0] for rows in results) == ["posted", "replayed"]
        assert [row[1:] for row in results[0]] == [row[1:] for row in results[1]]
        assert [row[2:] for row in results[0]] == [
            ("coupon", Decimal("2.12")),
            ("principal", Decimal("100.00")),
        ]
        async with migrator.connect() as conn:
            assert (
                await conn.execute(
                    select(Holding.quantity, Holding.cost_basis).where(
                        Holding.portfolio_id == world.first,
                        Holding.coin_id == coin,
                    )
                )
            ).one() == (0, 0)
            assert await conn.scalar(select(Account.cash).where(Account.id == world.first)) == (
                Decimal("1236.68")
            )
        async with migrator.begin() as conn:
            await conn.execute(
                update(BondContractHead)
                .where(BondContractHead.issue_id == issue)
                .values(
                    hold_review_id=review,
                    hold_reason="fixture_hold",
                )
            )
            assert (
                await conn.execute(
                    text(
                        "SELECT outcome FROM public.close_portfolio("
                        ":owner,:portfolio,:key,'Strategy A','freeze_at_closure_v1')"
                    ),
                    {"owner": world.owner, "portfolio": world.first, "key": uuid4()},
                )
            ).scalar_one() == ("closed")
            assert (
                await conn.execute(
                    text(
                        "SELECT status FROM public.bond_payment_entitlements("
                        "ARRAY[:portfolio]::bigint[],"
                        "statement_timestamp())"
                    ),
                    {"portfolio": world.first},
                )
            ).all() == []
        assert await apply() == [("replayed", *row[1:]) for row in results[0]]
    finally:
        await migrator.dispose()


async def test_payment_runtime_roles_and_schema_refusals(
    retained_migration_db: AsyncEngine,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0029")
    async with db.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await install_runtime_grants_for_revision(conn, "0029")
        assert await conn.scalar(text(ACL_SQL)) == ACL_0029_SHA256
        with pytest.raises(SchemaAdmissionError, match="incompatible_schema"):
            await require_schema(conn, consumer="bond_payment")
    await asyncio.to_thread(run_test_migration, "0030")
    async with db.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0030")
        assert await require_schema(conn, consumer="bond") == "0030"
        assert await conn.scalar(text(ACL_SQL)) == ACL_0030_SHA256
        with pytest.raises(SchemaAdmissionError, match="incompatible_schema"):
            await require_schema(conn, consumer="bond_payment")
    await asyncio.to_thread(run_test_migration, "0031")
    async with db.begin() as conn:
        assert await conn.scalar(text(ACL_SQL)) == ACL_0031_FROM_0030_SHA256
        assert await conn.scalar(text(CATALOGUE_0023_SQL)) == CATALOGUE_0031_SHA256
        await install_runtime_grants_for_revision(conn, "0031")
        assert await conn.scalar(text(ACL_SQL)) == ACL_0031_SHA256

    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            assert await require_migrator(conn) == "0031"
            now = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
            world = await seed_portfolio_world(conn)
            identity = await _seed_input(conn, suffix="1", now=now)
            _, issue, _ = identity
            review = await _review(conn, issue, now)
            await conn.execute(
                insert(BondContractHead).values(
                    issue_id=issue,
                    review_id=review,
                    changed_at=now,
                )
            )
            due = now - timedelta(hours=1)
            await _obligation(conn, issue, review, due, kind="principal", coupon_percent=None)
            await _book_fixture_fill(
                conn,
                identity=identity,
                owner=world.owner,
                portfolio=world.first,
                before=0,
                after=100,
                cash_before=Decimal("1234.56"),
                at=due - timedelta(days=2),
            )
        async with db.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE birja_app"))
            assert await require_schema(conn, consumer="bond_payment") == "0031"
            assert (
                await conn.execute(
                    text("""
                SELECT current_user,
                 has_function_privilege('public.bond_payment_entitlements(bigint[],timestamptz)',
                                        'EXECUTE'),
                 has_function_privilege('public.apply_bond_payments(bigint,bigint)','EXECUTE'),
                 has_table_privilege('public.bond_payment_receipts','INSERT')
            """)
                )
            ).one() == ("birja_app", True, False, False)
            assert (
                await conn.scalar(
                    text(
                        "SELECT amount FROM public.bond_payment_entitlements("
                        "ARRAY[:portfolio]::bigint[],statement_timestamp())",
                    ),
                    {"portfolio": world.first},
                )
                == 100
            )
        async with db.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE birja_scheduler"))
            assert await require_schema(conn, consumer="bond_payment") == "0031"
            assert (
                await conn.execute(
                    text("""
                SELECT current_user,
                 has_column_privilege('public.accounts','cash','UPDATE'),
                 has_column_privilege('public.holdings','cost_basis','UPDATE'),
                 has_table_privilege('public.bond_payment_receipts','INSERT'),
                 has_function_privilege(
                     'public.bond_payment_read(bigint[],bigint,timestamptz,boolean)','EXECUTE')
            """)
                )
            ).one() == ("birja_scheduler", False, False, False, False)
            assert (
                await conn.execute(
                    text(
                        "SELECT issue_id,portfolio_id "
                        "FROM public.bond_payment_candidates(NULL,NULL,NULL,1)"
                    )
                )
            ).one() == (issue, world.first)
            assert (
                await conn.execute(
                    text(
                        "SELECT disposition,amount "
                        "FROM public.apply_bond_payments(:issue,:portfolio)",
                    ),
                    {"issue": issue, "portfolio": world.first},
                )
            ).one() == ("posted", Decimal("100.00"))

        for change in (
            "DROP FUNCTION public.bond_payment_candidates(date,bigint,bigint,integer)",
            "ALTER FUNCTION public.bond_payment_candidates(date,bigint,bigint,integer)"
            " OWNER TO birja_scheduler",
            "GRANT EXECUTE ON FUNCTION public.apply_bond_payments(bigint,bigint) TO birja_app",
            "ALTER DEFAULT PRIVILEGES FOR ROLE birja_migrator GRANT SELECT ON TABLES TO birja_app",
        ):
            with pytest.raises(SchemaAdmissionError, match="incompatible_authority"):
                async with db.begin() as conn:
                    await conn.execute(text(change))
                    await require_schema(conn, consumer="bond_payment")
    finally:
        await migrator.dispose()
