"""A read-only statement for one explicitly owned active portfolio."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import TYPE_CHECKING, Any, Literal

from fastapi import HTTPException
from sqlalchemy import BigInteger, Text, and_, case, cast, func, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.selectable import CTE, Select

from app.core.config import MarketValuationSettings, Settings
from app.db.metal_bootstrap import METAL_ROSTER, lock_metal_symbol
from app.db.schema_contract import SUPPORTED
from app.models.bond import BondInputVersion, BondIssue
from app.models.bond_payment import BondContractHead, BondContractReview
from app.models.metal import MetalObservation, MetalSourceReview
from app.models.price import Coin, Price
from app.models.stock import StockInstrument, StockQuote
from app.models.stock_execution import StockFillFacts
from app.models.trade import Holding
from app.models.user import Account, User
from app.services.access_list import stock_access_allowed, stock_collection_allowed
from app.services.bond_authority import NEW_YORK
from app.services.bond_markets import bond_market_state, contract_refusal
from app.services.metal_valuation import MetalCaptureDetail, MetalHoldingMark, value_metal_holding
from app.services.portfolio_math import (
    PendingBondCash,
    PortfolioValue,
    PositionInput,
    PositionValue,
    calculate_portfolio,
)
from app.services.prices import age_seconds, freshness
from app.services.stock_eligibility import execution_snapshot_query, executions_from_snapshot
from app.services.stock_valuation import (
    CatalogHoldingValuation,
    StockMark,
    StockValuation,
    catalog_valuation_query,
    catalog_valuation_sessions,
    value_catalog_holding,
    value_stock,
)

if TYPE_CHECKING:
    from app.services.portfolios import OwnedActivePortfolio

PortfolioPriceStatus = Literal["fresh", "aging", "stale", "unpriced"]


@dataclass(frozen=True)
class BondMark:
    state: Literal["modeled", "principal_due", "unavailable"]
    reason: str | None = None
    source_id: str | None = None
    source_version: str | None = None
    observed_on: date | None = None
    valuation_date: date | None = None
    clean_per_100: Decimal | None = None
    accrued_per_100: Decimal | None = None
    dirty_per_100: Decimal | None = None


@dataclass(frozen=True)
class HoldingValue(PositionValue):
    age_seconds: int | None
    status: PortfolioPriceStatus
    stock_mark: StockMark | None
    catalog_id: str | None = None
    listing_exchange: Literal["NYSE", "NASDAQ"] | None = None
    bond_mark: BondMark | None = None
    metal_mark: MetalHoldingMark | None = None


@dataclass(frozen=True)
class PortfolioSnapshot(PortfolioValue):
    portfolio_id: str
    name: str
    description: str
    holdings: tuple[HoldingValue, ...]
    valued_at: datetime
    prices_as_of: datetime | None
    fresh_seconds: int
    stale_seconds: int
    bond_aware: bool
    metal_aware: bool = False
    metal_holdings: tuple[MetalCaptureDetail, ...] = ()


async def get_portfolio(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    settings: Settings,
    now: datetime | None = None,
) -> PortfolioSnapshot:
    return (
        await load_portfolio_snapshots(
            db,
            owner_id=portfolio.user_id,
            portfolio_ids=[portfolio.portfolio_id],
            settings=settings,
            now=now,
        )
    )[0]


async def load_portfolio_snapshots(
    db: AsyncSession,
    *,
    owner_id: int,
    portfolio_ids: list[int] | None = None,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[PortfolioSnapshot, ...]:
    return await _load_portfolio_snapshots(
        db,
        owner_id=owner_id,
        portfolio_ids=portfolio_ids,
        settings=settings,
        clock=lambda: now or datetime.now(UTC),
        daily_root_locked=False,
    )


async def load_daily_portfolio_snapshot(
    db: AsyncSession,
    *,
    owner_id: int,
    portfolio_id: int,
    settings: MarketValuationSettings,
    clock: Callable[[], datetime],
) -> PortfolioSnapshot | None:
    """Hold the exact active root from the first financial read through append."""
    if not await db.scalar(
        select(
            func.public.lock_portfolio_daily_value_root(
                cast(owner_id, BigInteger), cast(portfolio_id, BigInteger)
            )
        )
    ):
        return None
    (snapshot,) = await _load_portfolio_snapshots(
        db,
        owner_id=owner_id,
        portfolio_ids=[portfolio_id],
        settings=settings,
        clock=clock,
        daily_root_locked=True,
    )
    return snapshot


async def _load_portfolio_snapshots(
    db: AsyncSession,
    *,
    owner_id: int,
    portfolio_ids: list[int] | None,
    settings: MarketValuationSettings,
    clock: Callable[[], datetime],
    daily_root_locked: bool,
) -> tuple[PortfolioSnapshot, ...]:
    """One financial snapshot and one shared final authority/ownership check.

    None selects every active root; explicit IDs must all remain available.
    Bounded root selection precedes the holding joins, including in corrupt
    over-cap states. Never truncate a strategy or poll markets per strategy.
    """
    if (
        type(owner_id) is not int
        or not 0 < owner_id <= 9223372036854775807
        or portfolio_ids is not None
        and (
            not isinstance(portfolio_ids, list)
            or len(portfolio_ids) > 10
            or any(type(p) is not int or not 0 < p <= 9223372036854775807 for p in portfolio_ids)
            or len(set(portfolio_ids)) != len(portfolio_ids)
        )
    ):
        raise HTTPException(422, detail={"code": "invalid_input"})
    if portfolio_ids == []:
        return ()
    # Compatibility admission is metadata only. Older approved schemas can
    # omit bond payment tables and functions even for a cash-only account.
    versions = (
        await (await db.connection()).scalars(
            text("SELECT version_num FROM public.alembic_version")
        )
    ).all()
    if len(versions) != 1 or versions[0] not in SUPPORTED["portfolio"]:
        raise HTTPException(503, detail={"code": "service_unavailable"})
    bond_aware = versions[0] in SUPPORTED["bond_payment"]
    metal_aware = versions[0] in SUPPORTED["metal_daily"]
    if metal_aware and daily_root_locked:
        # Keep the selected observations eligible for append across publication.
        # The daily caller already holds the account root before these locks.
        for symbol in METAL_ROSTER:
            await lock_metal_symbol(db, symbol)
    root_query = select(Account.id).where(
        Account.user_id == owner_id,
        Account.closed_at.is_(None),
    )
    if portfolio_ids is not None:
        root_query = root_query.where(Account.id.in_(portfolio_ids))
    roots = root_query.order_by(Account.id).limit(11).cte("selected_portfolios")
    # Scalar columns prevent identity-map reuse or lazy reads. The positive-quantity
    # predicate stays in ON so a cash-only account still produces one row.
    captured_at = clock()
    owned_positions = (
        select(Holding.coin_id)
        .join(roots, Holding.portfolio_id == roots.c.id)
        .where(
            Holding.user_id == owner_id,
            Holding.quantity > 0,
        )
    )
    authority = execution_snapshot_query(captured_at).cte("portfolio_market")
    sort_by = (Account.id, Coin.symbol, Coin.id)
    # Ship the shared catalog projection once, even when many books own it.
    catalog_positions = case(
        (
            func.row_number().over(order_by=sort_by) == 1,
            catalog_valuation_query(owned_positions, settings, captured_at),
        )
    ).label("catalog_positions")
    # Original quote-generation rights are authenticated by immutable accounting
    # evidence. They never supply a new cash/quantity/price financial snapshot.
    proof = (
        select(StockFillFacts.authority)
        .where(
            StockFillFacts.portfolio_id == Account.id,
            StockFillFacts.user_id == Account.user_id,
            StockFillFacts.coin_id == Coin.id,
            StockFillFacts.authority["quote"]["admission_generation"]
            == func.to_jsonb(StockQuote.admission_generation),
        )
        .order_by(StockFillFacts.trade_id)
        .limit(1)
        .correlate(Account, Coin, StockQuote)
        .scalar_subquery()
    )
    financial = (
        select(
            Account.id.label("portfolio_id"),
            Account.name.label("portfolio_name"),
            Account.description,
            Account.cash,
            Account.starting_cash,
            Coin.symbol,
            Coin.name,
            Coin.is_active,
            Holding.quantity,
            Holding.cost_basis,
            Price.mid,
            Price.as_of,
            Coin.id.label("coin_id"),
            Coin.asset_class,
            StockInstrument.provider_asset_id,
            proof.label("original_authority"),
            catalog_positions,
            *authority.c,
        )
        .select_from(Account)
        .join(roots, roots.c.id == Account.id)
        .outerjoin(
            Holding,
            and_(
                Holding.portfolio_id == Account.id,
                Holding.user_id == Account.user_id,
                Holding.quantity > 0,
            ),
        )
        .outerjoin(Coin, Coin.id == Holding.coin_id)
        .outerjoin(Price, and_(Price.coin_id == Coin.id, Coin.asset_class == "crypto"))
        .outerjoin(StockInstrument, StockInstrument.coin_id == Coin.id)
        .outerjoin(StockQuote, StockQuote.coin_id == Coin.id)
        .join(authority, true())
        .where(
            Account.user_id == owner_id,
            Account.closed_at.is_(None),
        )
        .order_by(*sort_by)
    )
    if bond_aware:
        financial = _include_bond_facts(financial, roots)
    if metal_aware:
        financial = _include_metal_facts(financial, captured_at)
    result = await db.execute(financial)
    rows = result.all()
    grouped: dict[int, list[Any]] = {}
    for row in rows:
        grouped.setdefault(row.portfolio_id, []).append(row)
    if len(grouped) > 10:
        raise HTTPException(409, detail={"code": "portfolio_limit"})
    if portfolio_ids is not None and set(grouped) != set(portfolio_ids):
        raise HTTPException(status_code=404, detail={"code": "portfolio_unavailable"})
    if not rows:
        return ()
    if daily_root_locked:
        # The scheduler records portfolio accounting and has no access to user emails.
        allow_stock_mark = await stock_collection_allowed(settings)
    else:
        email = None
        if settings.auth_allowed_emails_file:
            email = await db.scalar(select(User.email).where(User.id == owner_id))
        allow_stock_mark = await stock_access_allowed(settings, email)
    # Check membership again in the same statement as current market authority.
    # READ COMMITTED gives this a fresh view after the financial await. Include
    # every owner root for overview so a newly created/closed root cannot silently
    # disappear from a supposedly complete comparison.
    # Retain shared root locks until the caller's read transaction ends. A
    # closer/owner writer cannot commit between the final await and response
    # serialization. No financial values are reread or changed by this check.
    current_roots = root_query.order_by(Account.id).limit(11)
    if not daily_root_locked:
        current_roots = current_roots.with_for_update(read=True, of=Account)
    current_ids = current_roots.subquery()
    current_at = clock()
    original_catalog = {row["coin_id"]: row for row in rows[0].catalog_positions or []}
    current_query = execution_snapshot_query(current_at).add_columns(
        select(func.array_agg(current_ids.c.id)).scalar_subquery().label("active_ids")
    )
    if original_catalog:
        current_query = current_query.add_columns(
            catalog_valuation_query(tuple(original_catalog), settings, current_at).label(
                "catalog_positions"
            )
        )
    if bond_aware:
        issues = {row.BondIssue.id for row in rows if row.BondIssue is not None}
        issues.update(
            item["issue_id"]
            for book in grouped.values()
            for item in book[0].bond_entitlements or []
            if item["status"] == "pending"
        )
        current_query = current_query.add_columns(
            func.clock_timestamp().label("bond_checked_at"),
            select(
                func.jsonb_object_agg(
                    BondIssue.id,
                    func.jsonb_build_array(
                        BondIssue.active_input_version_id,
                        BondContractHead.review_id,
                        BondContractHead.hold_review_id,
                    ),
                )
            )
            .select_from(BondIssue)
            .outerjoin(BondContractHead, BondContractHead.issue_id == BondIssue.id)
            .where(BondIssue.id.in_(issues))
            .scalar_subquery()
            .label("bond_authority"),
        )
    if metal_aware and any(row.asset_class == "metal" for row in rows):
        review = aliased(
            MetalSourceReview,
            select(MetalSourceReview)
            .order_by(MetalSourceReview.revision.desc())
            .limit(1)
            .subquery(),
            name="metal_current_review",
        )
        current_query = (
            current_query.add_columns(review)
            .outerjoin(review, true())
            .execution_options(populate_existing=True)
        )
    current_raw = (await db.execute(current_query)).one()
    valued_at = clock()  # One advancing time after BOTH awaits.
    if set(current_raw.active_ids or []) != set(grouped):
        raise HTTPException(404, detail={"code": "portfolio_unavailable"})
    original = (
        executions_from_snapshot(rows[0], settings, now=valued_at) if allow_stock_mark else {}
    )
    current = (
        executions_from_snapshot(current_raw, settings, now=valued_at) if allow_stock_mark else {}
    )
    catalog = {}
    if original_catalog:
        current_catalog = {row["coin_id"]: row for row in current_raw.catalog_positions or []}
        original_sessions = catalog_valuation_sessions(rows[0], settings, valued_at)
        current_sessions = catalog_valuation_sessions(current_raw, settings, valued_at)
        catalog = {
            coin_id: value_catalog_holding(
                row,
                current_catalog.get(coin_id),
                original_sessions=original_sessions,
                current_sessions=current_sessions,
                settings=settings,
                now=valued_at,
                allow_mark=allow_stock_mark,
            )
            for coin_id, row in original_catalog.items()
        }
    return tuple(
        _assemble_snapshot(
            book,
            original,
            current,
            current_raw,
            catalog,
            settings,
            captured_at,
            valued_at,
            durable_only=daily_root_locked,
            bond_aware=bond_aware,
            metal_aware=metal_aware,
        )
        for book in grouped.values()
    )


def _include_metal_facts(statement: Select[Any], captured_at: datetime) -> Select[Any]:
    observation = aliased(
        MetalObservation,
        select(MetalObservation)
        .where(
            Coin.asset_class == "metal",
            Coin.symbol.in_(tuple(METAL_ROSTER)),
            MetalObservation.coin_id == Coin.id,
            MetalObservation.published_at <= captured_at,
        )
        .order_by(MetalObservation.price_date.desc())
        .limit(1)
        .correlate(Coin)
        .lateral(),
        name="metal_observation",
    )
    original = aliased(MetalSourceReview, name="metal_original_review")
    return (
        statement.add_columns(observation, original)
        .outerjoin(observation, true())
        .outerjoin(original, original.revision == observation.review_revision)
        .execution_options(populate_existing=True)
    )


def _include_bond_facts(statement: Select[Any], roots: CTE) -> Select[Any]:
    # Capture once after acquiring the financial statement's MVCC snapshot,
    # so observable committed bond receipts also suppress their own receivables.
    captured = (
        select(func.clock_timestamp().label("at"))
        .cte("bond_valuation_clock")
        .prefix_with("MATERIALIZED")
    )
    scoped_ids = select(func.array_agg(roots.c.id)).scalar_subquery()
    rows = func.public.bond_payment_entitlements(scoped_ids, captured.c.at).table_valued(
        "portfolio_id", "issue_id", "kind", "due_on", "status", "amount", "review_id"
    )
    cash = (
        select(
            rows.c.portfolio_id,
            func.jsonb_agg(
                func.jsonb_build_object(
                    "issue_id",
                    BondIssue.id,
                    "issue_key",
                    BondIssue.issue_key,
                    "name",
                    Coin.name,
                    "kind",
                    rows.c.kind,
                    "effective_on",
                    rows.c.due_on,
                    "amount",
                    cast(rows.c.amount, Text),
                    "status",
                    rows.c.status,
                    "review_id",
                    rows.c.review_id,
                    "valid_until",
                    BondContractReview.valid_until,
                )
            ).label("entries"),
        )
        .select_from(captured)
        .join(rows, true())
        .join(BondIssue, BondIssue.id == rows.c.issue_id)
        .join(Coin, Coin.id == BondIssue.coin_id)
        .outerjoin(BondContractReview, BondContractReview.id == rows.c.review_id)
        .where(rows.c.status.in_(("pending", "held", "unavailable", "inconsistent")))
        .group_by(rows.c.portfolio_id)
        .cte("owned_bond_entitlements")
    )
    return (
        statement.add_columns(
            captured.c.at.label("bond_captured_at"),
            BondIssue,
            BondInputVersion,
            BondContractHead,
            BondContractReview,
            cash.c.entries.label("bond_entitlements"),
        )
        .join(captured, true())
        .outerjoin(BondIssue, BondIssue.coin_id == Coin.id)
        .outerjoin(BondInputVersion, BondInputVersion.id == BondIssue.active_input_version_id)
        .outerjoin(BondContractHead, BondContractHead.issue_id == BondIssue.id)
        .outerjoin(BondContractReview, BondContractReview.id == BondContractHead.review_id)
        .outerjoin(cash, cash.c.portfolio_id == Account.id)
        .execution_options(populate_existing=True)
    )


def _pending_cash(
    row: Any, current: Any, held_face: dict[str, Decimal]
) -> tuple[tuple[PendingBondCash, ...], set[str]]:
    pending = []
    unresolved = set()
    authority = current.bond_authority or {}
    for item in row.bond_entitlements or []:
        issue_key = item["issue_key"]
        proof = authority.get(str(item["issue_id"]))
        if (
            item["status"] != "pending"
            or proof is None
            or proof[1:] != [item["review_id"], None]
            or datetime.fromisoformat(item["valid_until"]) <= current.bond_checked_at
        ):
            unresolved.add(issue_key)
            continue
        amount = Decimal(item["amount"])
        principal = item["kind"] == "principal"
        if principal and held_face.get(issue_key) != amount:
            unresolved.add(issue_key)
            continue
        pending.append(
            PendingBondCash(
                issue_key,
                item["name"],
                item["kind"],
                date.fromisoformat(item["effective_on"]),
                amount,
                included_in_holding_value=principal,
            )
        )
    return tuple(sorted(pending, key=lambda x: (x.effective_on, x.issue_key, x.kind))), unresolved


def _bond_position(
    row: Any, current: Any, *, par: PendingBondCash | None, unresolved: bool
) -> tuple[PositionInput, BondMark]:
    issue, head, review = row.BondIssue, row.BondContractHead, row.BondContractReview
    at, checked_at = row.bond_captured_at, current.bond_checked_at
    reason, mark, mid, as_of, tradable = "contract_review_unavailable", None, None, None, False
    proof = (current.bond_authority or {}).get(str(issue.id)) if issue is not None else None
    if unresolved and par is None:
        reason = "payment_under_review"
    elif (
        issue is not None
        and head is not None
        and proof is not None
        and proof[1:] == [head.review_id, head.hold_review_id]
    ):
        refusal = contract_refusal(head, review, checked_at)
        if refusal is not None:
            reason = refusal
        elif par is not None and review is not None:
            mid = Decimal(1)
            as_of = at
            mark = BondMark(
                "principal_due",
                source_id=review.source_id,
                source_version=review.source_version,
                observed_on=review.verified_at.astimezone(NEW_YORK).date(),
                valuation_date=at.astimezone(NEW_YORK).date(),
            )
        elif proof[0] == issue.active_input_version_id:
            state = bond_market_state(issue, row.BondInputVersion, at, (head, review))
            qualified, packet = state.qualification, state.packet
            price, evidence = qualified.price, qualified.evidence
            reason = qualified.reason
            if price is not None and evidence is not None and packet is not None:
                if evidence.expires_at <= checked_at:
                    reason = "observation_expired"
                elif (
                    any(
                        coupon.entitlement_cutoff <= checked_at
                        and coupon.payment_date > price.valuation_date
                        for coupon in packet.issue.terms.schedule
                    )
                    or checked_at.astimezone(NEW_YORK).date() > price.valuation_date
                ):
                    reason = "payment_under_review"
                else:
                    with localcontext() as context:
                        context.prec = 64
                        mid = price.dirty_per_100.scaleb(-2)
                    as_of = at
                    mark = BondMark(
                        "modeled",
                        source_id=evidence.source_id,
                        source_version=evidence.source_version,
                        observed_on=packet.issue.observation.observed_on,
                        valuation_date=price.valuation_date,
                        clean_per_100=price.clean_per_100,
                        accrued_per_100=price.accrued_per_100,
                        dirty_per_100=price.dirty_per_100,
                    )
                    tradable = (
                        state.session.closes_at is not None and checked_at < state.session.closes_at
                    )
    return (
        PositionInput(
            row.symbol,
            row.name,
            row.is_active and tradable,
            row.quantity,
            row.cost_basis,
            mid,
            as_of,
            asset_class="bond",
            coin_id=str(row.coin_id),
            issue_key=issue.issue_key if issue is not None else None,
        ),
        mark or BondMark("unavailable", reason=reason),
    )


def _assemble_snapshot(
    rows: list[Any],
    original: dict[int, Any],
    current: dict[int, Any],
    current_raw: Any,
    catalog: dict[int, CatalogHoldingValuation],
    settings: MarketValuationSettings,
    captured_at: datetime,
    valued_at: datetime,
    *,
    durable_only: bool,
    bond_aware: bool,
    metal_aware: bool,
) -> PortfolioSnapshot:
    positions = []
    marks = {}
    bond_marks = {}
    metal_marks: dict[int, MetalHoldingMark] = {}
    metal_bases: dict[int, Decimal] = {}
    pending: tuple[PendingBondCash, ...] = ()
    unresolved: set[str] = set()
    unvalued_bond_count = sum(row.asset_class == "bond" for row in rows) if not bond_aware else 0
    if bond_aware:
        held_face = {
            row.BondIssue.issue_key: row.quantity for row in rows if row.BondIssue is not None
        }
        pending, unresolved = _pending_cash(rows[0], current_raw, held_face)
        par_covered = {item.issue_key for item in pending if item.included_in_holding_value}
        unvalued_bond_count = len(unresolved.difference(held_face) | (unresolved & par_covered))
    principal = {item.issue_key: item for item in pending if item.included_in_holding_value}
    for row in rows:
        if row.asset_class != "stock":
            continue
        candidate = catalog.get(row.coin_id)
        if candidate is not None:
            marks[row.coin_id] = candidate.value
        elif row.symbol.startswith("@"):
            marks[row.coin_id] = StockValuation(None, StockMark())
        else:
            marks[row.coin_id] = value_stock(
                original.get(row.coin_id),
                current.get(row.coin_id),
                raw=rows[0],
                current_raw=current_raw,
                proof=row.original_authority,
                now=valued_at,
            )
    for row in rows:
        if row.symbol is None:
            continue
        if row.asset_class == "bond":
            if bond_aware:
                issue_key = row.BondIssue.issue_key if row.BondIssue is not None else None
                position, current_bond_mark = _bond_position(
                    row,
                    current_raw,
                    par=principal.get(issue_key or ""),
                    unresolved=issue_key in unresolved,
                )
                positions.append(position)
                bond_marks[row.coin_id] = current_bond_mark
            continue
        if row.asset_class == "metal":
            valuation = None
            if metal_aware:
                valuation = value_metal_holding(
                    coin_id=row.coin_id,
                    symbol=row.symbol,
                    is_active=row.is_active,
                    observation=row.metal_observation,
                    original_review=row.metal_original_review,
                    current_review=current_raw.metal_current_review,
                    captured_at=captured_at,
                    valued_at=valued_at,
                )
                metal_marks[row.coin_id] = valuation.mark
                metal_bases[row.coin_id] = row.cost_basis
            positions.append(
                PositionInput(
                    row.symbol,
                    row.name,
                    row.is_active,
                    row.quantity,
                    row.cost_basis,
                    valuation.mid if valuation is not None else None,
                    valuation.as_of if valuation is not None else None,
                    asset_class="metal",
                    coin_id=str(row.coin_id),
                )
            )
            continue
        stock = marks.get(row.coin_id)
        candidate = catalog.get(row.coin_id)
        restricted = row.asset_class == "stock" and row.symbol.startswith("@")
        symbol, name, active = row.symbol, row.name, row.is_active
        if candidate is not None:
            symbol, name, active = candidate.symbol, candidate.name, candidate.exchange is not None
        elif restricted:
            symbol, name, active = "STOCK", "Restricted stock", False
        if stock is not None and durable_only and not stock.daily_aggregate_allowed:
            stock = StockValuation(None, stock.mark)
        positions.append(
            PositionInput(
                symbol,
                name,
                active,
                row.quantity,
                row.cost_basis,
                stock.mid if stock is not None else row.mid,
                stock.mark.event_at if stock is not None else row.as_of,
                asset_class=row.asset_class,
                coin_id=str(row.coin_id),
                provider_asset_id=None if restricted else row.provider_asset_id,
                units_safe=stock.mark.units_safe if stock is not None else True,
            )
        )
    value = calculate_portfolio(
        rows[0].cash,
        rows[0].starting_cash,
        positions,
        unvalued_bond_count=unvalued_bond_count,
        pending_bond_cash=pending,
    )
    holdings = []
    metal_holdings = []
    for p in value.holdings:
        coin_id = int(p.coin_id)
        age = age_seconds(p.as_of, valued_at) if p.as_of is not None else None
        metal_mark = metal_marks.get(coin_id)
        status: PortfolioPriceStatus = "unpriced"
        if age is not None:
            status = (
                "fresh"
                if metal_mark is not None
                else freshness(age, settings.price_fresh_seconds, settings.price_stale_seconds)
            )
        if metal_mark is not None:
            metal_holdings.append(
                MetalCaptureDetail(
                    coin_id=coin_id,
                    quantity=p.quantity,
                    cost_basis=metal_bases[coin_id],
                    current_value=p.current_value,
                    unrealized_pl=p.unrealized_pl,
                    unrealized_pl_percent=p.unrealized_pl_percent,
                    allocation_percent=p.allocation_percent,
                    observation_id=(
                        int(metal_mark.observation_id)
                        if metal_mark.observation_id is not None
                        else None
                    ),
                    valuation_review_revision=(
                        int(metal_mark.review_revision)
                        if metal_mark.state == "valued" and metal_mark.review_revision is not None
                        else None
                    ),
                    unavailable_reason=metal_mark.reason,
                )
            )
        mark = marks.get(coin_id)
        candidate = catalog.get(coin_id)
        holdings.append(
            HoldingValue(
                **asdict(p),
                age_seconds=age,
                status=status,
                stock_mark=mark.mark if mark is not None else None,
                catalog_id=candidate.catalog_id if candidate is not None else None,
                listing_exchange=candidate.exchange if candidate is not None else None,
                bond_mark=bond_marks.get(coin_id),
                metal_mark=metal_mark,
            )
        )
    return PortfolioSnapshot(
        portfolio_id=str(rows[0].portfolio_id),
        name=rows[0].portfolio_name,
        description=rows[0].description,
        **{f.name: getattr(value, f.name) for f in fields(value) if f.name != "holdings"},
        holdings=tuple(holdings),
        valued_at=valued_at,
        prices_as_of=min((p.as_of for p in positions if p.as_of is not None), default=None),
        fresh_seconds=settings.price_fresh_seconds,
        stale_seconds=settings.price_stale_seconds,
        bond_aware=bond_aware,
        metal_aware=metal_aware,
        metal_holdings=tuple(metal_holdings),
    )
