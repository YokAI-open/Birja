"""Exercise dividend source conflicts and stale snapshots with synthetic evidence."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.models.corporate_action import StockActionRevision, StockActionSource, StockActionState
from app.models.stock import StockDataAdmission
from app.services import corporate_actions
from app.services.alpaca_actions import ActionBatch, ActionObservation
from tests.portfolio_fixtures import portfolio_session
from tests.test_dividend_launch_eligibility import _fixture_complete_window
from tests.test_stock_admission import admitted
from tests.test_stock_catalog_finance_migration import finance_0025 as finance_0025
from tests.test_stock_catalog_financial_actions import (
    _authority,
    _catalog_review,
    _dividend,
    _featured_dividend_review,
    _scheduler,
)
from tests.test_stock_catalog_financial_actions import scoped_actions as scoped_actions
from tests.test_stock_catalog_promotion import finance_0026 as finance_0026
from tests.test_stock_catalog_sql_actions import action_case as action_case
from tests.test_stock_catalog_sql_actions import cash


def _snapshot(action):
    return ActionBatch(observations=(ActionObservation(action),), complete=True)


@pytest.mark.parametrize("conflict", ["calendar", "corroboration", "issue_replacement"])
async def test_featured_ingestion_holds_dividend_source_conflicts(scoped_actions, conflict):
    conn, case = scoped_actions
    before = await cash(conn, case.world.first)
    action = _dividend(case)
    if conflict == "calendar":
        # A reviewed dividend on a Saturday has no qualifying regular-session cutoff.
        saturday = action.ex_date + timedelta(days=(5 - action.ex_date.weekday()) % 7)
        action = replace(
            action,
            process_date=saturday,
            ex_date=saturday,
            record_date=saturday,
            payable_date=saturday,
        )
    grant, action = await _featured_dividend_review(conn, case, action)
    original = None
    expected_hold = None
    if conflict == "corroboration":
        action = replace(action, dividend_evidence_digest="b" * 64)
        expected_hold = "dividend_evidence_unavailable"
    elif conflict == "issue_replacement":
        async with _scheduler(conn) as db, db.begin():
            (original,) = await corporate_actions.persist_action_batch(db, _snapshot(action), grant)
            assert original.classification == "supported_dividend"
        # Review now describes a different issue under the same retained source event ID.
        replacement_asset = "synthetic-replacement-apple"
        review = grant.scope["dividend_evidence"][0] | {
            "provider_asset_id": replacement_asset,
            "evidence_digest": "b" * 64,
        }
        grant = replace(grant, scope=grant.scope | {"dividend_evidence": [review]})
        await conn.execute(
            text("UPDATE stock_instruments SET provider_asset_id=:asset WHERE coin_id=:coin"),
            {"asset": replacement_asset, "coin": action.coin_id},
        )
        await conn.execute(
            text("""
                UPDATE stock_data_admissions SET scope=CAST(:scope AS jsonb) WHERE product='actions'
            """),
            {"scope": json.dumps(grant.scope)},
        )
        action = replace(action, observed_at=datetime.now(UTC), dividend_evidence_digest="b" * 64)
        expected_hold = "dividend_identity_changed"

    async with _scheduler(conn) as db, db.begin():
        (held,) = await corporate_actions.persist_action_batch(db, _snapshot(action), grant)
        revision = await db.get(StockActionRevision, held.revision_id)
        assert held.classification == "uncertain"
        assert held.reason == ("identity_change" if original else "conflicting")
        assert revision.verified_cutoff is None
        assert revision.normalized_terms.get("ingest_hold") == expected_hold
        assert await corporate_actions.persistent_action_holds(db, action.coin_id)
        if original is not None:
            retained = await db.get(StockActionRevision, original.revision_id)
            assert retained.classification == "supported_dividend"
            assert retained.normalized_terms["provider_asset_id"] == "synthetic-apple"
            assert held.event_id == original.event_id and held.revision_id != original.revision_id
            assert revision.source_id == retained.source_id
    assert await cash(conn, case.world.first) == before


async def test_catalog_launch_rechecks_reviewed_terms_and_owner_snapshot(
    scoped_actions, monkeypatch
):
    conn, case = scoped_actions
    before = await cash(conn, case.world.first)
    action = await _catalog_review(conn, case, _dividend(case), "a" * 64)
    async with _scheduler(conn) as db, db.begin():
        catalog = await _authority(db, case)
        (revision,) = await corporate_actions.persist_action_batch(
            db, _snapshot(action), None, catalog=catalog
        )
        assert revision.classification == "supported_dividend"
    await _fixture_complete_window(conn, case, action, catalog, case.grant, "1" * 64)

    async with _scheduler(conn) as db, db.begin():
        (snapshot,) = await corporate_actions.derive_dividend_entitlements(
            db, revision.event_id, catalog=catalog
        )
        valid = await corporate_actions.dividend_launch_eligibility(
            db, revision.event_id, launch_date=action.payable_date, catalog=catalog
        )
        assert valid.status == "verified" and valid.candidates == (snapshot,)
        assert valid.proof is not None and snapshot.eligible_quantity == 2
        retained = await db.get(StockActionRevision, revision.revision_id)
        state = await db.get(StockActionState, action.coin_id)
        awaiting_monitor = StockActionState(coin_id=action.coin_id)
        assert (
            await corporate_actions._revision_observation(
                db, retained, awaiting_monitor, known_sweep=None
            )
            is None
        )
        proof_scope = {
            "catalog": catalog,
            "evidence": None,
            "mapping": None,
            "account": catalog.binding.account,
            "server": catalog.binding.server,
            "require_completed": True,
        }
        checked = datetime.now(UTC)
        assert await corporate_actions.current_dividend_revision(
            db, retained, action, valid.proof.cutoff, state, checked, **proof_scope
        )
        for disputed, cutoff in (
            (replace(action, rate=Decimal("0.51")), valid.proof.cutoff),
            (action, replace(valid.proof.cutoff, cutoff=case.cutoff + timedelta(microseconds=1))),
        ):
            assert not await corporate_actions.current_dividend_revision(
                db, retained, disputed, cutoff, state, checked, **proof_scope
            )
        other_scope = await corporate_actions.dividend_launch_eligibility(
            db,
            revision.event_id,
            launch_date=action.payable_date,
            account="another",
            catalog=catalog,
        )
        assert other_scope.status == "held" and not other_scope.candidates
        revoked_calendar = replace(
            catalog, calendar=replace(catalog.calendar, derived_allowed=False)
        )
        no_cutoff = await corporate_actions.dividend_launch_eligibility(
            db, revision.event_id, launch_date=action.payable_date, catalog=revoked_calendar
        )
        assert (no_cutoff.status, no_cutoff.reason) == ("held", "source_proof_unavailable")

        # A conflicting read between validation and proof assembly fails closed.
        source_reads = 0
        get_record = db.get

        async def read_disappearing_source(model, ident, **options):
            nonlocal source_reads
            if model is StockActionSource:
                source_reads += 1
                if source_reads == 2:
                    return None
            return await get_record(model, ident, **options)

        with monkeypatch.context() as reread:
            reread.setattr(db, "get", read_disappearing_source)
            missing_source = await corporate_actions.dividend_launch_eligibility(
                db, revision.event_id, launch_date=action.payable_date, catalog=catalog
            )
        assert source_reads == 2
        assert (missing_source.status, missing_source.reason) == (
            "held",
            "source_proof_unavailable",
        )

        review_reads = 0
        review_terms = corporate_actions._review_of_dividend

        def read_withdrawn_review(*args, **options):
            nonlocal review_reads
            review_reads += 1
            return review_terms(*args, **options) if review_reads == 1 else None

        with monkeypatch.context() as reread:
            reread.setattr(corporate_actions, "_review_of_dividend", read_withdrawn_review)
            missing_review = await corporate_actions.dividend_launch_eligibility(
                db, revision.event_id, launch_date=action.payable_date, catalog=catalog
            )
        assert review_reads == 2
        assert (missing_review.status, missing_review.reason) == (
            "held",
            "source_proof_unavailable",
        )

    # Each incomplete retained record must hold eligibility independently.
    for statement in (
        "UPDATE stock_action_events SET current_revision_id=NULL WHERE id=:event",
        "UPDATE stock_action_sources SET provider='unreviewed' WHERE event_id=:event",
        "DELETE FROM stock_action_observations WHERE event_id=:event",
    ):
        previous = await conn.begin_nested()
        try:
            await conn.execute(text(statement), {"event": revision.event_id})
            async with _scheduler(conn) as db, db.begin():
                incomplete = await corporate_actions.dividend_launch_eligibility(
                    db, revision.event_id, launch_date=action.payable_date, catalog=catalog
                )
                assert (incomplete.status, incomplete.reason) == (
                    "held",
                    "source_proof_unavailable",
                )
        finally:
            await previous.rollback()

    split = _dividend(
        case,
        event_type="forward_split",
        rate=None,
        units="pre_split",
        economic_at=case.cutoff,
        new_rate=Decimal(2),
        old_rate=Decimal(1),
    )
    previous = await conn.begin_nested()
    try:
        async with _scheduler(conn) as db, db.begin():
            (retained_split,) = await corporate_actions.persist_action_batch(
                db, _snapshot(split), None, catalog=catalog
            )
            assert retained_split.classification == "supported_forward_split"
            ineligible = await corporate_actions.dividend_launch_eligibility(
                db, retained_split.event_id, launch_date=action.payable_date, catalog=catalog
            )
            assert (ineligible.status, ineligible.reason) == ("held", "source_proof_unavailable")
    finally:
        await previous.rollback()

    # A newer, otherwise compatible snapshot cannot overstate an owner's past holdings.
    await conn.execute(
        text("""
            INSERT INTO stock_dividend_entitlements
              (event_id,portfolio_id,user_id,revision_id,cutoff,cutoff_rule,version,units_basis,
               unit_epoch,last_movement_sequence,eligible_quantity,state,fingerprint,supersedes_id)
            SELECT event_id,portfolio_id,user_id,revision_id,cutoff,cutoff_rule,version+1,
              units_basis,unit_epoch,last_movement_sequence,3,'eligible',:fingerprint,id
            FROM stock_dividend_entitlements WHERE id=:original
        """),
        {"original": snapshot.id, "fingerprint": "e" * 64},
    )
    async with _scheduler(conn) as db, db.begin():
        stale = await corporate_actions.dividend_launch_eligibility(
            db, revision.event_id, launch_date=action.payable_date, catalog=catalog
        )
        assert (stale.status, stale.reason) == ("held", "historical_snapshot_unavailable")
        assert not stale.candidates
    await conn.execute(
        text("UPDATE stock_action_state SET valid_until=NULL WHERE coin_id=:coin"),
        {"coin": action.coin_id},
    )
    async with _scheduler(conn) as db, db.begin():
        expired = await corporate_actions.dividend_launch_eligibility(
            db, revision.event_id, launch_date=action.payable_date, catalog=catalog
        )
        assert (expired.status, expired.reason) == ("held", "source_proof_unavailable")
    assert await cash(conn, case.world.first) == before
    assert (
        await conn.scalar(
            text("SELECT count(*) FROM stock_dividend_payments WHERE event_id=:event"),
            {"event": revision.event_id},
        )
        == 0
    )


async def test_featured_proof_requires_reference_after_completed_or_legacy_replay(scoped_actions):
    conn, case = scoped_actions
    grant, action = await _featured_dividend_review(conn, case, _dividend(case))
    reference = replace(
        admitted("reference"),
        reviewed_at=case.now - timedelta(minutes=10),
        valid_from=case.origin,
        valid_until=case.lease,
    )
    async with portfolio_session(conn) as db, db.begin():
        db.add(StockDataAdmission(**asdict(reference)))
    async with _scheduler(conn) as db, db.begin():
        (event,) = await corporate_actions.persist_action_batch(db, _snapshot(action), grant)
        state = await db.get(StockActionState, action.coin_id)
        state.journal_start_at = state.complete_from = case.origin
        assert event.classification == "supported_dividend"
    await _fixture_complete_window(conn, case, action, None, grant.generation, "1" * 64)

    async with _scheduler(conn) as db, db.begin():
        revision = await db.get(StockActionRevision, event.revision_id)
        state = await db.get(StockActionState, action.coin_id)
        mapping = await corporate_actions._mapping(db, action.coin_id)
        calendar = await corporate_actions._load_admission(db, "calendar")
        checked = datetime.now(UTC)
        cutoff = corporate_actions.dividend_cutoff(
            action, mapping.listing_exchange, checked, calendar
        )
        assert cutoff is not None
        scope = {
            "evidence": grant,
            "catalog": None,
            "account": "birja",
            "server": "birja",
        }
        assert await corporate_actions.current_dividend_revision(
            db,
            revision,
            action,
            cutoff,
            state,
            checked,
            mapping=mapping,
            require_completed=True,
            **scope,
        )
        assert (
            corporate_actions._review_of_dividend(
                action,
                action.provider_event_id,
                checked,
                mapping=replace(mapping, provider_verified_at=None),
                **scope,
            )
            is None
        )

    await conn.execute(text("DELETE FROM stock_data_admissions WHERE product='reference'"))
    async with _scheduler(conn) as db, db.begin():
        revision = await db.get(StockActionRevision, event.revision_id)
        state = await db.get(StockActionState, action.coin_id)
        assert not await corporate_actions.current_dividend_revision(
            db,
            revision,
            action,
            cutoff,
            state,
            checked,
            mapping=mapping,
            require_completed=True,
            **scope,
        )
        state.staged_continuation = {}
        assert not await corporate_actions.current_dividend_revision(
            db, revision, action, cutoff, state, checked, mapping=mapping, **scope
        )
