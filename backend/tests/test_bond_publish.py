import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.models.bond import BondInputVersion, BondIssue
from app.services.bond_authority import BondInputPacket, lock_bond_issue
from app.services.bond_qualification import BondRefused, qualify_replay_issue
from app.tasks import bond_publish
from app.tasks.bond_publish import BondPublication, publish_bond_input, review_bond_input
from tests.test_migrations import test_migration_url as migration_url

TREASURY_KEY = "us-treasury-note-2029-10-15-4875"
CORPORATE_KEY = "northern-trust-note-2030-11-19-4150"
BOND_TEST_NOW = datetime(2026, 12, 7, 16, tzinfo=UTC)
_ARCHIVE = (
    Path(__file__).resolve().parents[2]
    / ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json"
)


def bond_packet(issue_key: str, *, observed_on: str | None = None) -> BondInputPacket:
    archived = json.loads(_ARCHIVE.read_bytes())
    issue = next(row for row in archived["issues"] if row["terms"]["issue_id"] == issue_key)
    if observed_on:
        issue["observation"]["observed_on"] = observed_on
    return BondInputPacket.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "issue": issue,
                "order_calendar": {
                    "version": "sifma-us-2026-2027-fixture",
                    "source_url": "https://www.sifma.org/resources/guidelines/holiday-schedule",
                    "reviewed_at": "2026-12-06T19:46:18Z",
                    "valid_until": "2027-01-05T00:00:00Z",
                    "coverage_start": "2026-12-06",
                    "coverage_end": "2027-01-04",
                    "closed_dates": ["2026-12-25", "2027-01-01"],
                    "early_closes": [
                        {"day": "2026-12-24", "at": "14:00:00"},
                        {"day": "2026-12-31", "at": "14:00:00"},
                    ],
                },
            }
        )
    )


def updated_treasury(*, observed_on: str = "2026-12-04") -> BondInputPacket:
    payload = bond_packet(TREASURY_KEY, observed_on=observed_on).model_dump(mode="json")
    payload["issue"]["observation"].update(acquired_at="2026-12-07T14:00:00Z", digest="b" * 64)
    payload["issue"]["benchmark"]["sha256"] = "b" * 64
    return BondInputPacket.model_validate_json(json.dumps(payload))


@pytest.fixture
async def bond_publisher(
    engine: AsyncEngine, migrated: None
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    # The configured engine already passed the repository disposable-stack guard.
    async with engine.begin() as conn:
        owner = await conn.scalar(
            text("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public'")
        )
        assert owner in {"birja_migrator", "birja_test", "pg_database_owner"}
        if owner != "pg_database_owner":
            await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await conn.execute(text("TRUNCATE bond_fill_facts, bond_issues, bond_input_versions"))
    migrator = create_async_engine(migration_url())
    try:
        yield async_sessionmaker(migrator, expire_on_commit=False)
    finally:
        await migrator.dispose()
        async with engine.begin() as conn:
            await conn.execute(text("TRUNCATE bond_fill_facts, bond_issues, bond_input_versions"))
            if owner == "birja_migrator":
                await conn.execute(text("ALTER SCHEMA public OWNER TO birja_migrator"))
            elif owner == "birja_test":
                await conn.execute(text("ALTER SCHEMA public OWNER TO birja_test"))


async def publish_fixture(
    factory: async_sessionmaker[AsyncSession],
    packet: BondInputPacket,
    now: datetime = BOND_TEST_NOW,
) -> BondPublication:
    async with factory.begin() as db:
        return await publish_bond_input(db, packet, clock=lambda: now)


async def test_publication_independent_current_versions_and_historical_replay(
    bond_publisher: async_sessionmaker[AsyncSession],
) -> None:
    treasury = bond_packet(TREASURY_KEY)
    first = await publish_fixture(bond_publisher, treasury)
    corporate = await publish_fixture(bond_publisher, bond_packet(CORPORATE_KEY))
    duplicate = await publish_fixture(bond_publisher, treasury)
    swap = await publish_fixture(bond_publisher, updated_treasury())
    assert first.changed and corporate.changed and swap.changed
    assert not duplicate.changed and duplicate.version_id == first.version_id
    assert swap.version_id != first.version_id
    async with bond_publisher() as db:
        versions = {
            key: active
            for key, active in (
                await db.execute(select(BondIssue.issue_key, BondIssue.active_input_version_id))
            ).tuples()
        }
        assert versions == {TREASURY_KEY: swap.version_id, CORPORATE_KEY: corporate.version_id}
        prior = await db.get(BondInputVersion, first.version_id)
        assert prior is not None
        original = BondInputPacket.model_validate_json(json.dumps(prior.payload))
        assert qualify_replay_issue(original.issue, BOND_TEST_NOW).allowed
        assert prior.digest == first.digest
        assert await db.scalar(select(func.count()).select_from(BondInputVersion)) == 3


async def test_publication_rejects_stale_observation_and_accepts_revised_same_date(
    bond_publisher: async_sessionmaker[AsyncSession],
) -> None:
    first = await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY))
    same_date = await publish_fixture(bond_publisher, updated_treasury(observed_on="2026-12-03"))
    assert same_date.version_id != first.version_id
    latest = await publish_fixture(
        bond_publisher,
        updated_treasury(),
        BOND_TEST_NOW + timedelta(minutes=5),
    )
    with pytest.raises(BondRefused, match="observation_regressed"):
        await publish_fixture(bond_publisher, updated_treasury(observed_on="2026-12-03"))
    with pytest.raises(BondRefused, match="observation_expired"):
        await publish_fixture(
            bond_publisher,
            updated_treasury(),
            datetime(2026, 12, 8, 23, tzinfo=UTC),
        )
    async with bond_publisher() as db:
        assert await db.scalar(select(BondIssue.active_input_version_id)) == latest.version_id


async def test_publication_rejects_untrusted_identity_and_allows_shared_app_lock(
    bond_publisher: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    packet = bond_packet(TREASURY_KEY)
    bad = packet.model_dump(mode="json")
    bad["issue"]["terms"]["identifier"] = "OTHERNOTE"
    with pytest.raises(BondRefused, match="unknown_bond_issue"):
        review_bond_input(BondInputPacket.model_validate_json(json.dumps(bad)), BOND_TEST_NOW)
    async with AsyncSession(engine) as db, db.begin():
        await db.execute(text("SET LOCAL ROLE birja_app"))
        await lock_bond_issue(db, TREASURY_KEY)
        assert await db.scalar(text("SELECT current_user")) == "birja_app"
        assert not await db.scalar(text("SELECT has_table_privilege('bond_issues', 'UPDATE')"))
        with pytest.raises(ValueError, match="Authenticated restricted migrator required"):
            await publish_bond_input(db, packet, clock=lambda: BOND_TEST_NOW)
    async with bond_publisher() as db:
        assert await db.scalar(select(func.count()).select_from(BondIssue)) == 0


async def test_concurrent_identical_publications_share_one_version(
    bond_publisher: async_sessionmaker[AsyncSession],
) -> None:
    packet = bond_packet(TREASURY_KEY)
    left, right = await asyncio.gather(
        publish_fixture(bond_publisher, packet), publish_fixture(bond_publisher, packet)
    )
    assert left.version_id == right.version_id
    assert left.changed != right.changed


def test_normalized_operator_review_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class ReviewClock:
        @staticmethod
        def now(tz: object) -> datetime:
            return BOND_TEST_NOW

    monkeypatch.setattr(bond_publish, "datetime", ReviewClock)
    packet = bond_packet(CORPORATE_KEY)
    path = tmp_path / "packet.json"
    path.write_text(packet.model_dump_json(), encoding="utf-8")
    assert bond_publish.main(["review", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["issue_key"], result["digest"]) == (CORPORATE_KEY, packet.digest())
    assert result["price_kind"] == "modeled"
