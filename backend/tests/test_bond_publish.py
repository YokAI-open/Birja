import asyncio
import json
import runpy
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.models.bond import BondInputVersion, BondIssue
from app.models.bond_payment import BondContractHead, BondContractReview, BondObligation
from app.services import bond_markets
from app.services.bond_authority import BondInputPacket, lock_bond_issue
from app.services.bond_qualification import BondRefused, qualify_replay_issue
from app.tasks import bond_publish
from app.tasks.bond_publish import (
    BondPublication,
    publish_bond_contract,
    publish_bond_input,
    review_bond_input,
)
from tests.bond_payment_fixtures import (
    BOND_ARCHIVE,
    archived_contract_payload,
    contract_for_quote,
    reviewed_packet,
)
from tests.test_migrations import install_runtime_grants_for_revision, run_test_migration
from tests.test_migrations import retained_migration_db as retained_migration_db
from tests.test_migrations import test_migration_url as migration_url

TREASURY_KEY = "us-treasury-note-2029-10-15-4875"
CORPORATE_KEY = "northern-trust-note-2030-11-19-4150"
BOND_TEST_NOW = datetime(2026, 12, 7, 16, tzinfo=UTC)
_RESET = text(
    "TRUNCATE bond_payment_receipts, bond_obligations, bond_contract_heads, bond_contract_reviews, "
    "bond_fill_facts, bond_issues, bond_input_versions"
)


def bond_packet(issue_key: str, *, observed_on: str | None = None) -> BondInputPacket:
    archived = json.loads(BOND_ARCHIVE.read_bytes())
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
        await conn.execute(_RESET)
    migrator = create_async_engine(migration_url())
    try:
        yield async_sessionmaker(migrator, expire_on_commit=False)
    finally:
        await migrator.dispose()
        async with engine.begin() as conn:
            await conn.execute(_RESET)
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
        published = await publish_bond_input(
            db, packet, contract=contract_for_quote(packet), clock=lambda: now
        )
    if published.refusal is not None:
        raise BondRefused(published.refusal)
    return published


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


async def test_contract_renews_during_quote_outage_and_retains_obligation_slots(bond_publisher):
    packet = reviewed_packet(archived_contract_payload("treasury"))
    async with bond_publisher.begin() as writer:
        first = await publish_bond_contract(writer, packet, clock=lambda: BOND_TEST_NOW)
    async with bond_publisher() as db:
        slots = (await db.scalars(select(BondObligation.id).order_by(BondObligation.id))).all()
        assert len(slots) == 7
        issue = await db.scalar(select(BondIssue))
        assert issue is not None and issue.active_input_version_id is None

    updated = packet.model_dump(mode="json")
    now = datetime(2026, 12, 8, 23, tzinfo=UTC)
    updated["terms"]["review"].update(
        reviewed_at=now.isoformat(), valid_until=(now + timedelta(days=30)).isoformat()
    )
    updated["terms_sources"][0]["source_version"] = "verified terms-only renewal"
    renewal = reviewed_packet(updated)
    async with bond_publisher.begin() as writer:
        second = await publish_bond_contract(writer, renewal, clock=lambda: now)
    async with bond_publisher.begin() as writer:
        duplicate = await publish_bond_contract(writer, renewal, clock=lambda: now)
    async with bond_publisher() as db:
        assert second.review_id != first.review_id and second.changed and not second.held
        assert duplicate.review_id == second.review_id and not duplicate.changed
        assert await db.scalar(select(BondContractHead.review_id)) == second.review_id
        assert (
            await db.scalars(select(BondObligation.id).order_by(BondObligation.id))
        ).all() == slots
        assert await db.scalar(select(func.count()).select_from(BondInputVersion)) == 0


async def test_conflicting_contract_holds_only_its_issue_until_linked_resolution(bond_publisher):
    treasury = bond_packet(TREASURY_KEY)
    await publish_fixture(bond_publisher, treasury)
    await publish_fixture(bond_publisher, bond_packet(CORPORATE_KEY))
    changed = archived_contract_payload("treasury")
    now = BOND_TEST_NOW + timedelta(minutes=5)
    changed["terms"]["coupon_percent"] = "5.00"
    for row in changed["terms"]["treasury_rows"]:
        row["coupon_percent"] = "5.00"
    changed["terms"]["review"]["reviewed_at"] = now.isoformat()
    conflict = reviewed_packet(changed)
    async with bond_publisher.begin() as writer:
        held = await publish_bond_contract(writer, conflict, clock=lambda: now)
    assert held.held and held.changed
    async with bond_publisher() as db:
        state = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=now)
        neighbor = await bond_markets.load_bond_market_state(db, CORPORATE_KEY, as_of=now)
        assert state is not None and state.decision == "contract_review_hold"
        assert state.display_price is None
        assert neighbor is not None and neighbor.decision == "open"

    matching = archived_contract_payload("treasury")
    later = now + timedelta(minutes=5)
    matching["terms"]["review"]["reviewed_at"] = later.isoformat()
    renewal = reviewed_packet(matching)
    async with bond_publisher.begin() as writer:
        no_resolution = await publish_bond_contract(writer, renewal, clock=lambda: later)
    assert no_resolution.review_id == held.review_id and not no_resolution.changed
    assert no_resolution.held
    matching["resolves_review_id"] = held.review_id
    resolution = reviewed_packet(matching)
    async with bond_publisher.begin() as writer:
        cleared = await publish_bond_contract(writer, resolution, clock=lambda: later)
    async with bond_publisher() as db:
        assert cleared.changed and not cleared.held
        assert await db.get(BondContractReview, held.review_id) is not None
        current = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=later)
        assert current is not None and current.decision == "open"


async def test_corporate_downgrade_blocks_retained_price_and_quote_publication(bond_publisher):
    quote = bond_packet(CORPORATE_KEY)
    initial = await publish_fixture(bond_publisher, quote)
    now = BOND_TEST_NOW + timedelta(minutes=5)
    payload = contract_for_quote(quote).model_dump(mode="json")
    payload["terms"]["review"].update(high_grade=False, reviewed_at=now.isoformat())
    async with bond_publisher.begin() as writer:
        current = await publish_bond_contract(writer, reviewed_packet(payload), clock=lambda: now)
        assert current.changed and not current.held
    async with bond_publisher() as db:
        market = await bond_markets.load_bond_market_state(db, CORPORATE_KEY, as_of=now)
        assert market is not None and market.decision == "terms_unsupported"
        assert market.display_price is None
        assert market.version is not None and market.version.id == initial.version_id
        with pytest.raises(BondRefused, match="terms_unsupported"):
            await publish_bond_input(db, quote, clock=lambda: now)


async def test_contract_renews_from_retained_0030_while_price_is_stale(retained_migration_db):
    await asyncio.to_thread(run_test_migration, "0030")
    async with retained_migration_db.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0030")
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
    migrator = create_async_engine(migration_url())
    try:
        factory = async_sessionmaker(migrator, expire_on_commit=False)
        quote = bond_packet(TREASURY_KEY)
        contract = contract_for_quote(quote)
        async with factory.begin() as db:
            retained = await publish_bond_input(db, quote, clock=lambda: BOND_TEST_NOW)
            assert retained.version_id and retained.contract_review_id is None
            with pytest.raises(BondRefused, match="contract_packet_mismatch"):
                await publish_bond_input(db, quote, contract=contract, clock=lambda: BOND_TEST_NOW)
            market = await bond_markets.load_bond_market_state(
                db, TREASURY_KEY, as_of=BOND_TEST_NOW
            )
            assert market is not None and market.decision == "open"
        await asyncio.to_thread(run_test_migration, "0031")
        async with retained_migration_db.begin() as conn:
            await install_runtime_grants_for_revision(conn, "0031")
            await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        mature_clock = datetime(2026, 12, 8, 23, tzinfo=UTC)
        async with factory.begin() as db:
            market = await bond_markets.load_bond_market_state(
                db, TREASURY_KEY, as_of=BOND_TEST_NOW
            )
            assert market is not None and market.decision == "contract_review_unavailable"
            accepted = await publish_bond_input(
                db, quote, contract=contract, clock=lambda: mature_clock
            )
            assert accepted.refusal == "observation_expired"
            assert accepted.contract_review_id and accepted.version_id is None
        async with factory() as db:
            assert await db.scalar(select(BondIssue.active_input_version_id)) == retained.version_id
            assert (
                await db.scalar(select(BondContractHead.review_id)) == accepted.contract_review_id
            )
            assert await db.scalar(select(func.count()).select_from(BondObligation)) == 7
    finally:
        await migrator.dispose()


async def test_quote_only_requires_current_matching_terms(bond_publisher):
    quote = bond_packet(TREASURY_KEY)
    wrong_issue = contract_for_quote(bond_packet(CORPORATE_KEY))
    for contract, reason in [
        (None, "contract_review_unavailable"),
        (wrong_issue, "contract_packet_mismatch"),
    ]:
        async with bond_publisher.begin() as db:
            with pytest.raises(BondRefused, match=reason):
                await publish_bond_input(db, quote, contract=contract, clock=lambda: BOND_TEST_NOW)
    payload = archived_contract_payload("treasury")
    payload["terms"]["coupon_percent"] = "5.00"
    for row in payload["terms"]["treasury_rows"]:
        row["coupon_percent"] = "5.00"
    changed = reviewed_packet(payload)
    async with bond_publisher.begin() as db:
        receipt = await publish_bond_input(db, quote, contract=changed, clock=lambda: BOND_TEST_NOW)
        assert receipt.refusal == "contract_terms_conflict" and receipt.contract_review_id


async def test_contract_review_progression_requires_new_evidence(bond_publisher):
    quote = bond_packet(TREASURY_KEY)
    now = BOND_TEST_NOW + timedelta(minutes=5)
    await publish_fixture(bond_publisher, quote, now)
    for change in ("older review", "same time", "missing hold"):
        newer = archived_contract_payload("treasury")
        if change == "missing hold":
            newer["resolves_review_id"] = 99
            expected = "contract_hold_mismatch"
        else:
            expected = "contract_review_regressed"
            if change == "older review":
                newer["terms"]["review"]["reviewed_at"] = "2026-12-06T19:00:00Z"
            else:
                newer["terms_sources"][0]["source_version"] = "other scope proof at same time"
        async with bond_publisher.begin() as db:
            with pytest.raises(BondRefused, match=expected):
                await publish_bond_contract(db, reviewed_packet(newer), clock=lambda: now)


async def test_quote_revisions_reject_conflicts_and_keep_original_pointer(bond_publisher):
    quote = bond_packet(TREASURY_KEY)
    first = await publish_fixture(bond_publisher, quote)

    def candidate(case):
        body = quote.model_dump(mode="json")
        observation = body["issue"]["observation"]
        if case == "digest":
            observation["digest"] = body["issue"]["benchmark"]["sha256"] = "a" * 64
        elif case == "points":
            observation["points"][0]["rate_percent"] = "4"
        elif case == "order":
            body["order_calendar"]["reviewed_at"] = "2026-12-05T00:00:00Z"
        else:
            body["order_calendar"]["coverage_end"] = body["order_calendar"]["coverage_start"]
            body["order_calendar"]["closed_dates"] = []
            body["order_calendar"]["early_closes"] = []
        return BondInputPacket.model_validate_json(json.dumps(body))

    for case, reason in [
        ("digest", "observation_conflict"),
        ("points", "observation_conflict"),
        ("order", "review_regressed"),
        ("expired_order", "order_calendar_unavailable"),
    ]:
        async with bond_publisher.begin() as db:
            with pytest.raises(BondRefused, match=reason):
                await publish_bond_input(db, candidate(case), clock=lambda: BOND_TEST_NOW)
    replacement = quote.model_dump(mode="json")
    replacement["order_calendar"]["version"] = "equivalent order calendar revision"
    await publish_fixture(
        bond_publisher, BondInputPacket.model_validate_json(json.dumps(replacement))
    )
    with pytest.raises(BondRefused, match="superseded_input"):
        await publish_fixture(bond_publisher, quote)
    async with bond_publisher() as db:
        assert await db.scalar(select(BondIssue.active_input_version_id)) != first.version_id


async def test_operator_contract_lineage_rejects_untrusted_retained_metadata(monkeypatch):
    issue = BondIssue(id=1, active_input_version_id=1)
    packet = bond_packet(TREASURY_KEY)
    db = AsyncMock(spec=AsyncSession)
    db.get.return_value = None
    with pytest.raises(BondRefused, match="active_version_mismatch"):
        await bond_publish._retained_fingerprint(db, issue)
    db.get.return_value = BondInputVersion(id=1, issue_id=1, payload={})
    with pytest.raises(BondRefused, match="contract_lineage_unavailable"):
        await bond_publish._retained_fingerprint(db, issue)
    body = packet.model_dump(mode="json")
    body["issue"]["terms"]["terms_revision"] = "a" * 64
    changed = BondInputPacket.model_validate_json(json.dumps(body))
    monkeypatch.setattr(bond_publish, "retained_bond_input", lambda _, __: changed)
    with pytest.raises(BondRefused, match="contract_lineage_unavailable"):
        await bond_publish._retained_fingerprint(db, issue)
    db.scalar.return_value = BondIssue(id=1, issuer="different issuer", category="treasury")
    with pytest.raises(BondRefused, match="issue_registry_mismatch"):
        await bond_publish._issue(db, TREASURY_KEY, bond_publish.registered_bond(packet))


def test_operator_cli_review_and_refusal_receipts(tmp_path, monkeypatch, capsys):
    class ReviewClock:
        @staticmethod
        def now(tz):
            return BOND_TEST_NOW

    monkeypatch.setattr(bond_publish, "datetime", ReviewClock)
    packet = contract_for_quote(bond_packet(TREASURY_KEY))
    path = tmp_path / "contract.json"
    path.write_text(packet.model_dump_json(), encoding="utf-8")
    assert bond_publish.main(["review-contract", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["obligations"] == 7
    monkeypatch.setenv("BIRJA_BOND_DATABASE_URL", "sqlite+aiosqlite:///unused")
    assert bond_publish.main(["publish-contract", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["reason"] == "restricted_migrator_required"
    body = packet.model_dump(mode="json")
    body["terms"]["identifier"] = "UNKNOWN"
    path.write_text(json.dumps(body), encoding="utf-8")
    assert bond_publish.main(["review-contract", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["reason"] == "unknown_bond_issue"
    path.write_text("{}", encoding="utf-8")
    assert bond_publish.main(["review-contract", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["reason"] == "invalid_input_or_authority"

    monkeypatch.setattr(sys, "argv", [str(bond_publish.__file__), "review-contract", str(path)])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(bond_publish.__file__, run_name="__main__")
    assert exit_info.value.code == 2


async def test_operator_cli_publishes_terms_and_quote(
    bond_publisher, tmp_path, monkeypatch, capsys
):
    class ReviewClock:
        at = BOND_TEST_NOW

        @staticmethod
        def now(tz):
            return ReviewClock.at

    def guarded_connect(settings, *, migration):
        # The test pair is owned and loopback-only. Production TLS startup
        # is qualified against the compiled runtime in the candidate suite.
        assert settings.env == "prod" and migration
        assert settings.database_url == migration_url()
        return {}

    monkeypatch.setattr(bond_publish, "datetime", ReviewClock)
    monkeypatch.setattr(bond_publish, "database_connect_args", guarded_connect)
    monkeypatch.setenv("BIRJA_BOND_DATABASE_URL", migration_url())
    quote = bond_packet(TREASURY_KEY)
    quote_path = tmp_path / "quote.json"
    quote_path.write_text(quote.model_dump_json(), encoding="utf-8")
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(contract_for_quote(quote).model_dump_json(), encoding="utf-8")
    result = await asyncio.to_thread(bond_publish.main, ["publish-contract", str(contract_path)])
    assert result == 0
    contract = json.loads(capsys.readouterr().out)
    assert contract["changed"] and not contract["held"]
    result = await asyncio.to_thread(
        bond_publish.main, ["publish", str(quote_path), "--contract", str(contract_path)]
    )
    assert result == 0
    published = json.loads(capsys.readouterr().out)
    assert published["refusal"] is None and published["contract_review_id"] == contract["review_id"]
    assert published["changed"] and published["version_id"]
    assert await asyncio.to_thread(bond_publish.main, ["publish", str(quote_path)]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["version_id"] == published["version_id"] and not replay["changed"]

    ReviewClock.at = datetime(2026, 12, 8, 23, tzinfo=UTC)
    result = await asyncio.to_thread(
        bond_publish.main, ["publish", str(quote_path), "--contract", str(contract_path)]
    )
    assert result == 2
    partial = json.loads(capsys.readouterr().out)
    assert partial["refusal"] == "observation_expired"
    assert partial["version_id"] is None and partial["contract_review_id"] == contract["review_id"]
