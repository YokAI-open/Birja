"""Licensed marks for current and captured owned portfolio statements."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, Rounded, localcontext
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v2.portfolios import overview, portfolio
from app.db.metal_bootstrap import (
    METAL_ATTRIBUTION,
    METAL_LICENSE_URL,
    METAL_TERMS_URL,
    enroll_metal_roster,
)
from app.models.metal import MetalObservation, MetalSourceReview
from app.services import portfolio as statements
from app.services.metal_qualification import WORLDSPOTRATE_DAILY_BASIS, WORLDSPOTRATE_DAILY_ENDPOINT
from app.services.metal_valuation import value_metal_holding
from app.services.portfolios import OwnedActivePortfolio
from tests.portfolio_fixtures import seed_portfolio_world
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database

OBSERVED = datetime(2026, 12, 9, tzinfo=UTC)
PUBLISHED = OBSERVED + timedelta(days=1, minutes=15)
VALUED = PUBLISHED + timedelta(hours=22)
QUOTE_DEADLINE = OBSERVED + timedelta(hours=52)


def review(
    revision=1,
    *,
    deadline=QUOTE_DEADLINE + timedelta(days=1),
    reviewed_at=OBSERVED,
    withdrawn=False,
    purposes=("display", "valuation"),
):
    return MetalSourceReview(
        revision=revision,
        digest="0" * 64,
        source="worldspotrate",
        endpoint=WORLDSPOTRATE_DAILY_ENDPOINT,
        basis=WORLDSPOTRATE_DAILY_BASIS,
        terms_url=METAL_TERMS_URL,
        license_url=METAL_LICENSE_URL,
        attribution=METAL_ATTRIBUTION,
        reviewed_at=reviewed_at,
        valid_until=deadline,
        withdrawn=withdrawn,
        scopes={symbol: {"purposes": list(purposes)} for symbol in ("XAU", "XAG", "XPT")},
    )


def observation(*, coin_id=19, price="3900.005", observation_id=4):
    return MetalObservation(
        id=observation_id,
        coin_id=coin_id,
        review_revision=1,
        price_date=OBSERVED.date(),
        observed_at=OBSERVED,
        published_at=PUBLISHED,
        next_publication_at=OBSERVED + timedelta(days=2),
        valid_until=QUOTE_DEADLINE,
        price=Decimal(price),
        source="worldspotrate",
        basis=WORLDSPOTRATE_DAILY_BASIS,
        terms_url=METAL_TERMS_URL,
        license_url=METAL_LICENSE_URL,
        attribution=METAL_ATTRIBUTION,
    )


def value(*, original, current, mark, at=VALUED, active=True):
    return value_metal_holding(
        coin_id=19,
        symbol="XAU",
        is_active=active,
        observation=mark,
        original_review=original,
        current_review=current,
        captured_at=VALUED,
        valued_at=at,
    )


@pytest.mark.parametrize("deadline", [QUOTE_DEADLINE, VALUED + timedelta(minutes=5)])
def test_qualified_daily_mark_has_original_identity_and_earliest_deadline(deadline):
    original = review(deadline=VALUED)
    current = review(2, deadline=deadline)
    valued = value(original=original, current=current, mark=observation())
    assert valued.mid == Decimal("3900.005") and valued.as_of == OBSERVED
    mark = valued.mark
    assert mark.state == "valued" and mark.reason is None and mark.price_date == OBSERVED.date()
    assert mark.valid_until == deadline
    assert (mark.observation_id, mark.review_revision) == ("4", "2")
    assert (mark.source, mark.basis, mark.attribution, mark.license_url) == (
        "worldspotrate",
        WORLDSPOTRATE_DAILY_BASIS,
        METAL_ATTRIBUTION,
        METAL_LICENSE_URL,
    )


def test_price_projection_keeps_full_supported_precision_under_a_small_decimal_context():
    raw = "999999999999.9999999900"
    original = observation(price=raw)
    with localcontext(prec=3) as context:
        context.traps[Rounded] = True
        valued = value(original=review(), current=review(), mark=original)
    assert str(valued.mid) == "999999999999.99999999"
    assert str(original.price) == raw


@pytest.mark.parametrize(
    "current",
    [
        None,
        review(2, withdrawn=True),
        review(2, purposes=("display",)),
        review(2, purposes=("valuation",)),
        review(2, deadline=VALUED),
        review(2, reviewed_at=VALUED + timedelta(microseconds=1)),
    ],
)
def test_current_review_refusal_preserves_new_authority_identity(current):
    refused = value(original=review(), current=current, mark=observation())
    assert refused.mid is refused.as_of is None
    assert refused.mark.state == "unavailable" and refused.mark.reason == "review_unavailable"
    assert refused.mark.review_revision == (str(current.revision) if current else None)
    assert (
        refused.mark.observation_id is refused.mark.valid_until is refused.mark.price_date is None
    )


@pytest.mark.parametrize(
    "original",
    [None, review(2), review(withdrawn=True), review(purposes=("display",))],
)
def test_current_review_cannot_grandfather_unlicensed_original(original):
    refused = value(original=original, current=review(2), mark=observation())
    assert refused.mid is None and refused.mark.review_revision == "2"
    assert refused.mark.reason == "review_unavailable"


def test_quote_deadline_is_exclusive_after_financial_capture():
    refused = value(original=review(), current=review(2), mark=observation(), at=QUOTE_DEADLINE)
    assert refused.mid is refused.as_of is None
    assert refused.mark.reason == "price_expired"


@pytest.mark.parametrize("active, coin_id", [(False, 19), (True, 20)])
def test_inactive_or_different_coin_cannot_supply_a_price(active, coin_id):
    refused = value(
        original=review(), current=review(2), mark=observation(coin_id=coin_id), active=active
    )
    assert refused.mark.reason == "price_missing" and refused.mid is None


def test_a_mark_not_in_the_financial_snapshot_remains_missing():
    future = observation()
    future.published_at = VALUED + timedelta(microseconds=1)
    for mark in (None, future):
        refused = value(
            original=review(), current=review(2), mark=mark, at=VALUED + timedelta(seconds=1)
        )
        assert refused.mid is None and refused.mark.reason == "price_missing"


@pytest_asyncio.fixture
async def metal_book(scratch_database):
    admin, migrator = scratch_database
    await run_migration(migrator, "0033")
    await authorize_dev(admin, "0033")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        await enroll_metal_roster(conn)
        await conn.execute(
            text("UPDATE accounts SET cash=9994.73 WHERE id=:id"), {"id": world.first}
        )
        await conn.execute(text("UPDATE coins SET symbol='XAU' WHERE id=:id"), {"id": world.crypto})
        await conn.execute(
            text("INSERT INTO prices(coin_id,mid,as_of,source) VALUES (:id, 1, :at, 'fake')"),
            {"id": world.crypto, "at": VALUED},
        )
    async with async_sessionmaker(migrator).begin() as db:
        db.add(review())
        await db.flush()
        coins = dict(
            (await db.execute(text("SELECT symbol,id FROM coins WHERE asset_class='metal'"))).all()
        )
        for symbol, basis, price in (
            ("XAU", "3.83", "3900.005"),
            ("XAG", "0.05", "51.2500000000"),
            ("XPT", "1.39", "1450.00500001"),
        ):
            coin = coins[symbol]
            mark = observation(coin_id=coin, price=price)
            del mark.id  # The actual observation uses the database's identity column.
            db.add(mark)
            await db.execute(
                text("""INSERT INTO holdings(portfolio_id,user_id,coin_id,quantity,cost_basis)
                      VALUES (:portfolio,:owner,:coin,0.001,:basis)"""),
                {
                    "portfolio": world.first,
                    "owner": world.owner,
                    "coin": coin,
                    "basis": Decimal(basis),
                },
            )
    return admin, migrator, world, coins


async def test_real_detail_and_overview_value_exact_owned_metals(metal_book, settings, monkeypatch):
    admin, _, world, coins = metal_book

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return VALUED.astimezone(tz)

    monkeypatch.setattr(statements, "datetime", FrozenClock)
    statements_read = []

    def observe_statement(conn, cursor, statement, params, context, many):
        statements_read.append(statement)

    async with async_sessionmaker(admin)() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        event.listen(admin.sync_engine, "before_cursor_execute", observe_statement)
        try:
            one = await portfolio(OwnedActivePortfolio(world.first, world.owner), db, settings)
            assert len(statements_read) == 3
            statements_read.clear()
            books = await overview(SimpleNamespace(id=world.owner), db, settings)
            assert len(statements_read) == 3
        finally:
            event.remove(admin.sync_engine, "before_cursor_execute", observe_statement)
        assert [book.id for book in books] == [world.first, world.sibling]
        two, sibling = books
        assert one.total_value == two.total_value == Decimal("10000.23")
        assert one.class_values == two.class_values
        assert one.class_values["metals"] == Decimal("5.40")
        assert one.class_values["crypto"] == Decimal("0.10")
        assert one.class_allocation_percent["metals"] == Decimal("0.05")
        assert sibling.class_values["metals"] == Decimal("0.00")
        assert sibling.total_value == Decimal("4321.29")
        assert one.holdings == two.holdings
        holdings = {holding.coin_id: holding for holding in one.holdings}
        assert holdings[str(world.crypto)].symbol == "XAU"
        assert holdings[str(world.crypto)].metal_mark is None
        gold = holdings[str(coins["XAU"])]
        assert gold.mid == Decimal("3900.005") and gold.status == "fresh"
        assert gold.unrealized_pl == Decimal("0.07") and gold.as_of == OBSERVED
        assert gold.metal_mark.valid_until == QUOTE_DEADLINE
        assert gold.metal_mark.price_date == OBSERVED.date()
        assert gold.metal_mark.review_revision == "1" and gold.metal_mark.observation_id.isdecimal()
        for statement in (one, two):
            wire = {row["symbol"]: row for row in statement.model_dump(mode="json")["holdings"]}
            assert wire["XAG"]["mid"] == "51.25000000"
            assert wire["XPT"]["mid"] == "1450.00500001"
        stored = await db.scalar(
            text("SELECT price::text FROM metal_observations WHERE coin_id = :coin"),
            {"coin": coins["XAG"]},
        )
        assert stored == "51.2500000000"
        assert one.model_dump(mode="json")["holdings"][0]["quantity"] == "0.00100000"
        for owner, book in ((world.foreign_owner, world.first), (world.owner, world.closed)):
            with pytest.raises(HTTPException) as unavailable:
                await portfolio(OwnedActivePortfolio(book, owner), db, settings)
            assert unavailable.value.status_code == 404


async def test_clocks_and_withdrawal_use_the_final_authority(metal_book, settings, monkeypatch):
    admin, migrator, world, _ = metal_book
    async with async_sessionmaker(admin)() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        clocks = iter((VALUED, VALUED, QUOTE_DEADLINE))
        (expired,) = await statements._load_portfolio_snapshots(
            db,
            owner_id=world.owner,
            portfolio_ids=[world.first],
            settings=settings,
            clock=lambda: next(clocks),
            daily_root_locked=False,
        )
        assert expired.valued_at == QUOTE_DEADLINE
        assert expired.known_value == Decimal("9994.83") and expired.total_value is None
        assert expired.unvalued_holding_count == 3 and expired.class_values.metals is None
        for holding in expired.holdings:
            if holding.asset_class == "metal":
                assert (
                    holding.metal_mark.reason == "price_expired" and holding.current_value is None
                )

    async def withdraw_between_reads(settings, owner):
        assert owner == world.owner
        async with async_sessionmaker(migrator).begin() as db:
            db.add(review(2, reviewed_at=VALUED, withdrawn=True))
        return False

    monkeypatch.setattr(statements, "personal_stock_access", withdraw_between_reads)
    async with async_sessionmaker(admin)() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        (withdrawn,) = await statements.load_portfolio_snapshots(
            db, owner_id=world.owner, portfolio_ids=[world.first], settings=settings, now=VALUED
        )
        assert withdrawn.known_value == Decimal("9994.83") and withdrawn.total_value is None
        assert withdrawn.class_values.metals is withdrawn.class_allocation_percent.metals is None
        for holding in withdrawn.holdings:
            if holding.asset_class == "metal":
                assert holding.metal_mark.reason == "review_unavailable"
                assert holding.metal_mark.review_revision == "2"
                assert holding.mid is holding.metal_mark.valid_until is None


async def test_daily_snapshot_keeps_original_decimal_basis_and_licensed_evidence(
    metal_book, settings
):
    admin, _, world, coins = metal_book
    async with async_sessionmaker(admin)() as db:
        await db.execute(text("SET LOCAL ROLE birja_scheduler"))
        snapshot = await statements.load_daily_portfolio_snapshot(
            db,
            owner_id=world.owner,
            portfolio_id=world.first,
            settings=settings,
            clock=lambda: VALUED,
        )
        assert snapshot is not None and snapshot.valued_at == VALUED
        assert len(snapshot.metal_holdings) == 3 and snapshot.total_value == Decimal("10000.23")
        gold = next(item for item in snapshot.metal_holdings if item.coin_id == coins["XAU"])
        assert str(gold.quantity) == "0.00100000" and str(gold.cost_basis) == "3.83000000"
        assert gold.observation_id > 0 and gold.valuation_review_revision == 1
        assert gold.current_value == Decimal("3.90") and gold.unrealized_pl == Decimal("0.07")
        assert gold.unavailable_reason is None


async def test_publication_between_reads_does_not_replace_the_captured_mark(
    metal_book, settings, monkeypatch
):
    admin, migrator, world, coins = metal_book
    at = PUBLISHED + timedelta(days=1, minutes=1)

    async def publish_between_reads(settings, owner):
        assert owner == world.owner
        mark = observation(coin_id=coins["XAU"], price="4100.005")
        del mark.id
        mark.price_date += timedelta(days=1)
        mark.observed_at += timedelta(days=1)
        mark.published_at += timedelta(days=1)
        mark.next_publication_at += timedelta(days=1)
        mark.valid_until += timedelta(days=1)
        async with async_sessionmaker(migrator).begin() as publishing:
            publishing.add(mark)
        return False

    async with async_sessionmaker(admin)() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        target = {"owner_id": world.owner, "portfolio_ids": [world.first]}
        with monkeypatch.context() as patch:
            patch.setattr(statements, "personal_stock_access", publish_between_reads)
            (captured,) = await statements.load_portfolio_snapshots(
                db, **target, settings=settings, now=at
            )
        (updated,) = await statements.load_portfolio_snapshots(
            db, **target, settings=settings, now=at
        )
        original_gold = next(
            item for item in captured.holdings if item.coin_id == str(coins["XAU"])
        )
        updated_gold = next(
            item for item in updated.holdings if item.coin_id == original_gold.coin_id
        )
        assert original_gold.mid == Decimal("3900.005") and original_gold.as_of == OBSERVED
        assert updated_gold.mid == Decimal("4100.005")
        assert updated_gold.as_of == OBSERVED + timedelta(days=1)
        assert original_gold.metal_mark.observation_id != updated_gold.metal_mark.observation_id
