"""Owned valuation of contractual cash and bond face on guarded 0031."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v2 import portfolios as portfolio_routes
from app.models.bond import BondIssue
from app.schemas.portfolio import PortfolioOut
from app.services import portfolio as read_model
from app.services.bond_authority import NEW_YORK
from app.services.bond_markets import load_bond_market_state
from app.services.portfolio import load_portfolio_snapshots
from app.services.portfolio_daily_values import capture_portfolio_daily_value
from app.services.portfolios import OwnedActivePortfolio
from app.tasks.bond_payments import BondPaymentCursor, run_bond_payment_cycle
from app.tasks.bond_publish import publish_bond_contract, publish_bond_input
from tests.bond_payment_fixtures import (
    controlled_bond,
    controlled_quote,
    fill_bond,
    renew_contract,
    reviewed_packet,
)
from tests.portfolio_fixtures import seed_portfolio_world
from tests.test_bond_payments import bond_book, scratch_database
from tests.test_bond_portfolio_compatibility import seed_bond_fill
from tests.test_bond_schema import _seed_input
from tests.test_portfolio_daily_schema import authorize_dev, run_migration

__all__ = ["bond_book", "scratch_database"]


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ("review", "contract_review_unavailable"),
        ("version", "contract_review_unavailable"),
        ("terms_expiry", "contract_review_expired"),
        ("mark_expiry", "observation_expired"),
        ("cutoff", "payment_under_review"),
    ],
)
def test_raced_bond_authority_does_not_reuse_the_snapshot_mark(monkeypatch, changed, reason):
    at = datetime(2026, 12, 4, 17, tzinfo=UTC)
    checked = at + timedelta(seconds=1)
    valid_until = at + timedelta(days=1)
    issue = SimpleNamespace(id=1, issue_key="test-issue", active_input_version_id=5)
    head = SimpleNamespace(review_id=6, hold_review_id=None, changed_at=at)
    review = SimpleNamespace(
        verified_at=at, valid_until=checked if changed == "terms_expiry" else valid_until
    )
    row = SimpleNamespace(
        BondIssue=issue,
        BondContractHead=head,
        BondContractReview=review,
        BondInputVersion=None,
        bond_captured_at=at,
        symbol="BOND",
        name="Test bond",
        is_active=True,
        quantity=D("100"),
        cost_basis=D("99.38"),
        coin_id=8,
    )
    proof = [4 if changed == "version" else 5, 7 if changed == "review" else 6, None]
    fence = SimpleNamespace(bond_authority={"1": proof}, bond_checked_at=checked)
    qualified = SimpleNamespace(
        reason="qualified",
        price=SimpleNamespace(valuation_date=at.date()),
        evidence=SimpleNamespace(expires_at=checked if changed == "mark_expiry" else valid_until),
    )
    coupon = SimpleNamespace(entitlement_cutoff=checked, payment_date=valid_until.date())
    market = SimpleNamespace(
        qualification=qualified,
        packet=SimpleNamespace(issue=SimpleNamespace(terms=SimpleNamespace(schedule=[coupon]))),
    )
    monkeypatch.setattr(read_model, "bond_market_state", lambda *_: market)
    position, mark = read_model._bond_position(row, fence, par=None, unresolved=False)
    assert position.quantity == D("100") and position.cost_basis == D("99.38")
    assert position.mid is position.as_of is None and not position.is_active
    assert mark.state == "unavailable" and mark.reason == reason


def test_pending_projection_requires_reconciled_face_and_final_contract_evidence():
    at = datetime(2026, 12, 4, 17, tzinfo=UTC)
    base = {
        "issue_id": 1,
        "issue_key": "test-issue",
        "status": "pending",
        "review_id": 6,
        "valid_until": (at + timedelta(minutes=1)).isoformat(),
        "kind": "principal",
        "amount": "100.00",
    }
    rows = SimpleNamespace(bond_entitlements=[base])
    assert read_model._pending_cash(
        rows,
        SimpleNamespace(bond_authority={"1": [5, 6, None]}, bond_checked_at=at),
        {"test-issue": D("99")},
    ) == ((), {"test-issue"})
    for authority in ({}, {"1": [5, 7, None]}, {"1": [5, 6, 8]}):
        assert read_model._pending_cash(
            rows,
            SimpleNamespace(bond_authority=authority, bond_checked_at=at),
            {"test-issue": D("100")},
        ) == ((), {"test-issue"})
    assert read_model._pending_cash(
        rows,
        SimpleNamespace(
            bond_authority={"1": [5, 6, None]}, bond_checked_at=at + timedelta(minutes=1)
        ),
        {"test-issue": D("100")},
    ) == ((), {"test-issue"})


async def test_retained_projection_omits_successor_fields_and_rejects_unknown_head(
    scratch_database, settings
):
    admin, migrator = scratch_database
    await run_migration(migrator, "0030")
    await authorize_dev(admin, "0030")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        now = await conn.scalar(text("SELECT clock_timestamp()"))
        seed = await _seed_input(conn, suffix="6", now=now)
    async with async_sessionmaker(admin).begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        (retained,) = await load_portfolio_snapshots(
            db, owner_id=world.single_owner, settings=settings
        )
        data = PortfolioOut.from_value(retained).model_dump(mode="json")
        assert data["cash"] == data["total_value"] == "9876.54"
        assert "bonds" not in data["class_values"] and "pending_bond_cash" not in data
    async with admin.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        await seed_bond_fill(
            db, owner=world.single_owner, portfolio=world.single, instrument=seed, at=now
        )
    async with async_sessionmaker(admin).begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        (held,) = await load_portfolio_snapshots(db, owner_id=world.single_owner, settings=settings)
        old_shape = PortfolioOut.from_value(held).model_dump(mode="json")
        assert old_shape["unvalued_bond_count"] == old_shape["unvalued_holding_count"] == 1
        assert old_shape["total_value"] is None and old_shape["known_value"] == "9775.88"
        assert old_shape["holdings"] == [] and "pending_bond_cash" not in old_shape
    async with migrator.begin() as conn:
        await conn.execute(text("UPDATE public.alembic_version SET version_num='0034'"))
    async with async_sessionmaker(admin).begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        with pytest.raises(HTTPException) as unavailable:
            await load_portfolio_snapshots(db, owner_id=world.single_owner, settings=settings)
    assert unavailable.value.status_code == 503
    assert unavailable.value.detail == {"code": "service_unavailable"}


@pytest.mark.parametrize(
    "payment_state", ["before_cutoff", "detached", "after_due", "expired_quote", "downgraded"]
)
async def test_market_mark_and_detached_coupon_reconcile(scratch_database, settings, payment_state):
    admin, migrator = scratch_database
    await run_migration(migrator, "0031")
    await authorize_dev(admin, "0031")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        now = await conn.scalar(text("SELECT clock_timestamp()"))
    assert now is not None
    # Shift the reviewed fixture, leaving the snapshot and settlement clocks real.
    offset = {
        "before_cutoff": 25,
        "detached": 8,
        "after_due": 0,
        "expired_quote": 25,
        "downgraded": 0,
    }[payment_state]
    cohort = "treasury" if payment_state in {"before_cutoff", "expired_quote"} else "corporate"
    bond = controlled_bond(cohort, now + timedelta(days=offset))
    coupon = bond.schedule.obligations[0]
    operator = async_sessionmaker(migrator)
    factory = async_sessionmaker(admin)
    async with operator.begin() as db:
        admission = await publish_bond_input(
            db,
            controlled_quote(bond.entry_contract, bond.buy_at),
            contract=bond.entry_contract,
            clock=lambda: bond.buy_at,
        )
        assert admission.version_id is not None
    root = OwnedActivePortfolio(world.sibling, world.owner)
    fill = await fill_bond(
        factory,
        root,
        bond.issue_key,
        settings,
        bond.buy_at,
        face="100" if cohort == "treasury" else "2000",
    )
    current_contract = renew_contract(bond.entry_contract, now)
    async with operator.begin() as db:
        if payment_state == "expired_quote":
            assert (await publish_bond_contract(db, current_contract, clock=lambda: now)).changed
        else:
            result = await publish_bond_input(
                db,
                controlled_quote(current_contract, now),
                contract=current_contract,
                clock=lambda: now,
            )
            if payment_state == "detached":
                assert coupon.cutoff_at <= now < coupon.payable_at
                assert result.version_id is None and result.refusal == "entitlement_window"
            else:
                assert result.version_id is not None, result
    if payment_state == "downgraded":
        async with operator.begin() as db:
            changed_at = await db.scalar(text("SELECT clock_timestamp()"))
            before = await load_bond_market_state(db, bond.issue_key, as_of=changed_at)
            assert before is not None and before.qualification.allowed
            payload = current_contract.model_dump(mode="json")
            payload["terms"]["review"].update(high_grade=False, reviewed_at=changed_at.isoformat())
            downgrade = await publish_bond_contract(
                db, reviewed_packet(payload), clock=lambda: changed_at
            )
            assert downgrade.changed and not downgrade.held
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        (snapshot,) = await load_portfolio_snapshots(
            db, owner_id=root.user_id, portfolio_ids=[root.portfolio_id], settings=settings
        )
    (holding,) = [row for row in snapshot.holdings if row.asset_class == "bond"]
    assert holding.issue_key == bond.issue_key and holding.cost_basis == fill.total
    assert holding.bond_mark is not None
    if payment_state == "expired_quote":
        assert holding.bond_mark.state == "unavailable"
        assert holding.current_value is None and snapshot.known_value == snapshot.cash
        assert snapshot.pending_bond_cash == () and snapshot.unvalued_bond_count == 1
        return
    if payment_state in {"detached", "downgraded"}:
        assert holding.current_value is None
        assert snapshot.class_values.bonds is None and snapshot.unvalued_bond_count == 1
        assert snapshot.known_value == snapshot.cash + D("41.50")
        if payment_state == "downgraded":
            assert holding.bond_mark.reason == "terms_unsupported"
            assert not holding.is_active
    else:
        assert holding.bond_mark.state == "modeled"
        assert holding.bond_mark.valuation_date == now.astimezone(NEW_YORK).date()
        assert holding.bond_mark.dirty_per_100 is not None
        assert holding.current_value == (
            holding.bond_mark.dirty_per_100 * holding.quantity / 100
        ).quantize(D("0.01"))
        assert snapshot.unvalued_bond_count == 0
    if payment_state == "before_cutoff":
        assert now < coupon.cutoff_at
        assert snapshot.pending_bond_cash == ()
    else:
        (earned,) = snapshot.pending_bond_cash
        assert (earned.kind, earned.amount, earned.effective_on) == (
            "coupon",
            D("41.50"),
            coupon.due_on,
        )
        assert not earned.included_in_holding_value
        if payment_state == "after_due":
            assert coupon.payable_at <= now and holding.current_value is not None
            assert snapshot.known_value == snapshot.cash + holding.current_value + earned.amount
    if payment_state in {"after_due", "downgraded"}:
        async with factory.begin() as db:
            await db.execute(text("SET LOCAL ROLE birja_scheduler"))
            applied = (
                await db.execute(
                    text("""
                        SELECT disposition, amount FROM public.apply_bond_payments(
                            (SELECT id FROM bond_issues WHERE issue_key=:key), :root
                        )
                        """),
                    {"key": bond.issue_key, "root": root.portfolio_id},
                )
            ).one()
            assert tuple(applied) == ("posted", D("41.50"))
        async with factory.begin() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            (settled,) = await load_portfolio_snapshots(
                db, owner_id=root.user_id, portfolio_ids=[root.portfolio_id], settings=settings
            )
            assert settled.pending_bond_cash == ()
            assert [(item.coin_id, item.current_value) for item in settled.holdings] == [
                (item.coin_id, item.current_value) for item in snapshot.holdings
            ]
            assert settled.cash == snapshot.cash + D("41.50")
            assert settled.known_value == snapshot.known_value
    if payment_state == "detached":
        async with operator.begin() as db:
            changed_at = await db.scalar(text("SELECT clock_timestamp()"))
            conflict = renew_contract(current_contract, changed_at)
            payload = conflict.model_dump(mode="json")
            payload["terms"]["coupon_percent"] = "4.250"
            assert (
                await publish_bond_contract(db, reviewed_packet(payload), clock=lambda: changed_at)
            ).held
        async with factory.begin() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            (held,) = await load_portfolio_snapshots(
                db, owner_id=root.user_id, portfolio_ids=[root.portfolio_id], settings=settings
            )
            assert held.pending_bond_cash == () and held.known_value == held.cash
            assert held.unvalued_bond_count == 1 and held.class_values.bonds is None


async def test_pending_and_paid_values_agree_across_views_and_daily_capture(
    bond_book, settings, monkeypatch
):
    book = bond_book
    world = book.world
    factory = async_sessionmaker(book.admin)
    # Ordinary crypto holding retained by the fixture; give its owned snapshot
    # a known local test mark rather than letting it obscure bond completeness.
    async with book.admin.begin() as conn:
        now = await conn.scalar(text("SELECT clock_timestamp()"))
        current = await conn.scalar(
            select(BondIssue.issue_key).where(BondIssue.id == book.corporate.issue_id)
        )
        await conn.execute(
            text("INSERT INTO prices(coin_id,mid,as_of,source) VALUES(:coin,100,:at,'fake')"),
            {"coin": world.crypto, "at": now},
        )
    assert now is not None
    roots = [world.first, world.sibling]

    async def snapshots(db):
        return await load_portfolio_snapshots(
            db, owner_id=world.owner, portfolio_ids=roots, settings=settings
        )

    start = datetime.combine(now.date(), time(22, 30), UTC)

    async def capture(at):
        async with async_sessionmaker(book.scheduler).begin() as db:
            assert await db.scalar(text("SELECT session_user")) == "birja_scheduler"
            for root in roots:
                assert await capture_portfolio_daily_value(
                    db,
                    owner_id=world.owner,
                    portfolio_id=root,
                    expected_day=at.date(),
                    settings=settings,
                    clock=lambda: at,
                )
            assert not await capture_portfolio_daily_value(
                db,
                owner_id=world.owner,
                portfolio_id=world.closed,
                expected_day=at.date(),
                settings=settings,
                clock=lambda: at,
            )

    async def observations():
        async with factory.begin() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            return (
                await db.execute(
                    text("SELECT * FROM portfolio_daily_values ORDER BY utc_day, portfolio_id")
                )
            ).all()

    await capture(start)
    prior = await observations()
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        before = await snapshots(db)
    seller, buyer = before
    assert [row.asset_class for row in seller.holdings] == ["crypto"]
    assert [(row.amount, row.kind) for row in seller.pending_bond_cash] == [(D("2.44"), "coupon")]
    assert seller.total_value == book.treasury_cash + D("12.44")
    assert buyer.total_value == book.corporate_cash + D("2061.50")
    assert buyer.class_values.bonds == D("2041.50")
    assert seller.class_values.bonds == D("2.44")
    holding = next(row for row in buyer.holdings if row.asset_class == "bond")
    assert holding.issue_key == current
    assert (holding.quantity, holding.current_value, holding.cost_basis) == (
        D("2000"),
        D("2000"),
        book.corporate_basis,
    )
    assert holding.bond_mark is not None and holding.bond_mark.state == "principal_due"
    assert [item.included_in_holding_value for item in buyer.pending_bond_cash] == [False, True]
    for snapshot, stored in zip(before, prior, strict=True):
        statement = PortfolioOut.from_value(snapshot).model_dump(mode="json")
        overview = portfolio_routes.PortfolioOverview.from_value(snapshot).model_dump(mode="json")
        assert statement["pending_bond_cash"] == overview["pending_bond_cash"]
        assert statement["total_value"] == overview["total_value"]
        assert D(statement["total_value"]) == stored.total_value
        assert stored.valuation_complete

    # Commit payment between the financial read and its final owner/authority
    # fence; the in-flight response must still expose only the old complete facts.
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        execute = db.execute

        async def settle_after_read(statement, *args, **kwargs):
            first = await execute(statement, *args, **kwargs)
            if "owned_bond_entitlements" in str(statement):
                result = await run_bond_payment_cycle(book.scheduler, BondPaymentCursor())
                assert (result.status, result.posted) == ("ok", 3)
            return first

        monkeypatch.setattr(db, "execute", settle_after_read)
        during = await snapshots(db)
    assert tuple(p.cash for p in during) == tuple(p.cash for p in before)
    assert tuple(p.pending_bond_cash for p in during) == tuple(p.pending_bond_cash for p in before)

    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        after = await snapshots(db)
        (foreign,) = await load_portfolio_snapshots(
            db, owner_id=world.foreign_owner, settings=settings
        )
    assert foreign.pending_bond_cash == () and foreign.class_values.bonds == 0
    assert tuple(p.total_value for p in after) == tuple(p.total_value for p in before)
    assert after[0].cash == book.treasury_cash + D("2.44")
    assert after[1].cash == book.corporate_cash + D("2041.50")
    assert all(p.pending_bond_cash == () and p.class_values.bonds == 0 for p in after)
    assert all(h.asset_class != "bond" for p in after for h in p.holdings)
    await capture(start + timedelta(days=1))
    newest = await observations()
    assert newest[: len(prior)] == prior
    assert [item.total_value for item in newest[len(prior) :]] == [p.total_value for p in after]
