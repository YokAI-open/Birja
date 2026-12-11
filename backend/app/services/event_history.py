"""Private mixed-event History and its bounded versioned cursor."""

import base64
import binascii
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any, cast

from fastapi import HTTPException
from sqlalchemy import Text, false, literal, select, text, true, tuple_, union_all
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql import Select

from app.db.metal_bootstrap import METAL_ROSTER
from app.db.schema_contract import SUPPORTED
from app.models.bond import BondFillFacts, BondInputVersion, BondIssue
from app.models.bond_payment import BondObligation, BondPaymentReceipt
from app.models.corporate_action import (
    StockActionRevision,
    StockOwnershipMovement,
    StockSplitApplication,
)
from app.models.dividend import StockDividendDecision, StockDividendPayment
from app.models.metal import MetalFillFacts, MetalObservation
from app.models.price import Coin
from app.models.stock_catalog import StockCatalogListing
from app.models.stock_catalog_finance import StockCatalogFillEvidence, StockCatalogInstrument
from app.models.stock_execution import StockFillFacts
from app.models.trade import Trade
from app.schemas.event_history import (
    BondEventHistoryFilters,
    EventDividend,
    EventHistoryFilters,
    EventHistoryPage,
    MetalEventHistoryFilters,
)
from app.schemas.metals import MetalMarkOut
from app.services.bond_authority import NEW_YORK
from app.services.history import validate_portfolio_read
from app.services.metal_qualification import WORLDSPOTRATE_DAILY_BASIS
from app.services.portfolios import OwnedActivePortfolio

MAX_ID = 9223372036854775807
TIMESTAMP = re.compile(r"[1-9][0-9]{3}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z")
DEFAULT_FILTERS = EventHistoryFilters()
CURSOR_FIELDS = ("v", "portfolio_id", "recorded_at", "kind_rank", "source_id")
LEGACY_RANKS = (1, 2, 3, 4)
BOND_TRADE_RANK = 5
PAYMENT_RANKS = {"coupon": 6, "principal": 7}
METAL_TRADE_RANK = 8
HistoryFilters = EventHistoryFilters | BondEventHistoryFilters | MetalEventHistoryFilters


class InvalidCursor(ValueError):
    """Untrusted cursor violates the mixed-event contract."""


@dataclass(frozen=True)
class EventHistoryCursor:
    recorded_at: datetime
    kind_rank: int
    source_id: int
    portfolio_id: int
    filters: HistoryFilters = DEFAULT_FILTERS


def _bond_ranks(filters: HistoryFilters) -> tuple[int, ...]:
    if filters.asset not in ("all", "bond"):
        return ()
    if filters.activity == "all":
        return (BOND_TRADE_RANK, *PAYMENT_RANKS.values())
    if filters.activity in ("buy", "sell"):
        return (BOND_TRADE_RANK,)
    rank = PAYMENT_RANKS.get(filters.activity)
    return () if rank is None else (rank,)


def _cursor_version(rank: int, filters: HistoryFilters) -> int:
    if rank == METAL_TRADE_RANK:
        return 6
    if rank > LEGACY_RANKS[-1]:
        return 5
    return 4 if filters.filtered else 3


def _allows_metals(filters: HistoryFilters) -> bool:
    return filters.asset in ("all", "metal") and filters.activity in ("all", "buy", "sell")


def encode_cursor(
    value: EventHistoryCursor, *, include_bonds: bool = False, include_metals: bool = False
) -> str:
    if value.recorded_at.tzinfo is None or value.recorded_at.utcoffset() is None:
        raise InvalidCursor()
    if type(value.source_id) is not int or type(value.kind_rank) is not int:
        raise InvalidCursor()
    obj = {
        "v": _cursor_version(value.kind_rank, value.filters),
        "portfolio_id": str(value.portfolio_id),
        "recorded_at": value.recorded_at.astimezone(UTC)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z"),
        "kind_rank": value.kind_rank,
        "source_id": str(value.source_id),
    }
    if value.filters.filtered:
        obj.update(activity=value.filters.activity, asset=value.filters.asset)
    encoded = (
        base64.urlsafe_b64encode(json.dumps(obj, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )
    if type(value.portfolio_id) is not int:
        raise InvalidCursor()
    decode_cursor(
        encoded,
        expected_portfolio_id=value.portfolio_id,
        expected_filters=value.filters,
        include_bonds=include_bonds,
        include_metals=include_metals,
    )
    return encoded


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise InvalidCursor()
        obj[key] = value
    return obj


def decode_cursor(
    value: str,
    *,
    expected_portfolio_id: int,
    expected_filters: HistoryFilters = DEFAULT_FILTERS,
    include_bonds: bool = False,
    include_metals: bool = False,
) -> EventHistoryCursor:
    try:
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= 512
            or re.fullmatch(r"[A-Za-z0-9_-]+", value) is None
        ):
            raise InvalidCursor()
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=") != value:
            raise InvalidCursor()
        decoded = raw.decode("utf-8")
        obj = json.loads(decoded, object_pairs_hook=_object)
        expected_fields = (
            (*CURSOR_FIELDS, "activity", "asset") if expected_filters.filtered else CURSOR_FIELDS
        )
        if not isinstance(obj, dict) or set(obj) != set(expected_fields):
            raise InvalidCursor()
        if json.dumps(obj, separators=(",", ":"), ensure_ascii=True) != decoded:
            raise InvalidCursor()
        rank = obj["kind_rank"]
        if type(rank) is not int or type(obj["v"]) is not int:
            raise InvalidCursor()
        if rank in LEGACY_RANKS:
            if (
                expected_filters.asset in ("bond", "metal")
                or expected_filters.activity in PAYMENT_RANKS
            ):
                raise InvalidCursor()
        elif rank == METAL_TRADE_RANK:
            if (
                not include_metals
                or not _allows_metals(expected_filters)
                or tuple(obj) != expected_fields
            ):
                raise InvalidCursor()
        elif not include_bonds or rank not in _bond_ranks(expected_filters):
            raise InvalidCursor()
        if obj["v"] != _cursor_version(rank, expected_filters):
            raise InvalidCursor()
        if expected_filters.filtered and (
            obj["activity"],
            obj["asset"],
        ) != (expected_filters.activity, expected_filters.asset):
            raise InvalidCursor()
        portfolio_id = obj["portfolio_id"]
        if (
            not isinstance(portfolio_id, str)
            or re.fullmatch(r"[1-9][0-9]{0,18}", portfolio_id) is None
            or int(portfolio_id) > MAX_ID
            or type(expected_portfolio_id) is not int
            or int(portfolio_id) != expected_portfolio_id
        ):
            raise InvalidCursor()
        stamp, identifier = obj["recorded_at"], obj["source_id"]
        if not isinstance(stamp, str) or TIMESTAMP.fullmatch(stamp) is None:
            raise InvalidCursor()
        if not isinstance(identifier, str) or re.fullmatch(r"[1-9][0-9]{0,18}", identifier) is None:
            raise InvalidCursor()
        if int(identifier) > MAX_ID:
            raise InvalidCursor()
        return EventHistoryCursor(
            datetime.fromisoformat(stamp),
            rank,
            int(identifier),
            int(portfolio_id),
            expected_filters,
        )
    except (ValueError, TypeError, UnicodeError, binascii.Error) as exc:
        raise InvalidCursor() from exc


def _stamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _number(value: Decimal) -> str:
    # Database NUMERIC can preserve a signed zero; the public wire has one zero.
    return format(abs(value) if value == 0 else value, "f")


def _terms(row: StockDividendPayment | StockDividendDecision) -> dict[str, Any]:
    return {
        "eligible_quantity": _number(cast(Decimal, row.eligible_quantity)),
        "rate": _number(cast(Decimal, row.rate)),
        "cutoff": _stamp(cast(datetime, row.cutoff)),
        "ex_date": row.ex_date.isoformat() if row.ex_date is not None else None,
        "record_date": row.record_date.isoformat() if row.record_date is not None else None,
        "payable_date": cast(date, row.payable_date).isoformat(),
    }


def _action_identity(catalog_id: int | None, saved: object) -> dict[str, str]:
    if catalog_id is None and saved is None:
        return {}
    if catalog_id is None or saved != str(catalog_id):
        raise ValueError("Inconsistent retained catalog action identity")
    return {"catalog_id": str(catalog_id)}


def _dividend(
    row: StockDividendPayment, *, catalog_id: int | None, saved_catalog_id: object
) -> dict[str, Any]:
    return {
        "kind": "dividend",
        "id": f"dividend:{row.id}",
        "recorded_at": _stamp(row.recorded_at),
        "asset_type": "stock",
        "symbol": row.symbol,
        "name": row.company_name,
        "cash_delta": _number(row.original_amount),
        "payment_reference": f"dividend:{row.id}",
        "credited_amount": _number(row.original_amount),
        "credited_at": _stamp(row.recorded_at),
        **_action_identity(catalog_id, saved_catalog_id),
        **_terms(row),
    }


def _bond_sources(
    user_id: int,
    portfolio_id: int,
    filters: HistoryFilters,
    ranks: tuple[int, ...],
) -> list[Select[tuple[datetime, int, int]]]:
    sources: list[Select[tuple[datetime, int, int]]] = []
    if BOND_TRADE_RANK in ranks:
        trades = (
            select(Trade.created_at, literal(BOND_TRADE_RANK), Trade.id)
            .join(
                BondFillFacts,
                (BondFillFacts.trade_id == Trade.id)
                & (BondFillFacts.user_id == user_id)
                & (BondFillFacts.portfolio_id == portfolio_id)
                & (BondFillFacts.coin_id == Trade.coin_id),
            )
            .where(Trade.user_id == user_id, Trade.portfolio_id == portfolio_id)
        )
        if filters.activity in ("buy", "sell"):
            trades = trades.where(Trade.side == filters.activity)
        sources.append(trades)
    for kind, rank in PAYMENT_RANKS.items():
        if rank in ranks:
            sources.append(
                select(BondPaymentReceipt.recorded_at, literal(rank), BondPaymentReceipt.id).where(
                    BondPaymentReceipt.user_id == user_id,
                    BondPaymentReceipt.portfolio_id == portfolio_id,
                    BondPaymentReceipt.kind == kind,
                )
            )
    return sources


async def _project_bond_events(
    db: AsyncSession, user_id: int, portfolio_id: int, ids: dict[int, list[int]]
) -> dict[tuple[int, int], dict[str, Any]]:
    projected: dict[tuple[int, int], dict[str, Any]] = {}
    if trade_ids := ids.get(BOND_TRADE_RANK):
        fills = (
            await db.execute(
                select(Trade, BondFillFacts, BondIssue, BondInputVersion, Coin.symbol)
                .join(
                    BondFillFacts,
                    (BondFillFacts.trade_id == Trade.id)
                    & (BondFillFacts.user_id == user_id)
                    & (BondFillFacts.portfolio_id == portfolio_id)
                    & (BondFillFacts.coin_id == Trade.coin_id),
                )
                .join(
                    BondIssue,
                    (BondIssue.id == BondFillFacts.issue_id) & (BondIssue.coin_id == Trade.coin_id),
                )
                .join(
                    BondInputVersion,
                    (BondInputVersion.id == BondFillFacts.input_version_id)
                    & (BondInputVersion.issue_id == BondIssue.id),
                )
                .join(Coin, Coin.id == BondIssue.coin_id)
                .where(
                    Trade.user_id == user_id,
                    Trade.portfolio_id == portfolio_id,
                    Trade.id.in_(trade_ids),
                )
            )
        ).all()
        for trade, fill, issue, version, symbol in fills:
            projected[(BOND_TRADE_RANK, trade.id)] = {
                "kind": "bond_trade",
                "id": f"bond_trade:{trade.id}",
                "asset_type": "bond",
                "recorded_at": _stamp(trade.created_at),
                "filled_at": _stamp(fill.executed_at),
                "effective_on": fill.executed_at.astimezone(NEW_YORK).date().isoformat(),
                "symbol": symbol,
                "name": issue.issuer,
                "issue_key": issue.issue_key,
                "face": _number(trade.quantity),
                "side": trade.side,
                "cash_delta": _number(trade.cash_delta),
                "price": {
                    "price_kind": "modeled",
                    "model_version": version.model_version,
                    "clean_per_100": _number(fill.clean_per_100),
                    "accrued_per_100": _number(fill.accrued_per_100),
                    "dirty_per_100": _number(fill.dirty_per_100),
                    "source_id": version.source_id,
                    "source_version": version.source_version,
                    "observed_on": version.observed_on.isoformat(),
                },
            }
    payment_ids = [
        receipt_id for rank in PAYMENT_RANKS.values() for receipt_id in ids.get(rank, ())
    ]
    if payment_ids:
        receipts = (
            await db.execute(
                select(BondPaymentReceipt, BondIssue, Coin.symbol, BondObligation.coupon_percent)
                .join(BondIssue, BondIssue.id == BondPaymentReceipt.issue_id)
                .join(Coin, Coin.id == BondIssue.coin_id)
                .join(
                    BondObligation,
                    (BondObligation.id == BondPaymentReceipt.obligation_id)
                    & (BondObligation.issue_id == BondPaymentReceipt.issue_id)
                    & (BondObligation.kind == BondPaymentReceipt.kind)
                    & (BondObligation.due_on == BondPaymentReceipt.effective_on),
                )
                .where(
                    BondPaymentReceipt.user_id == user_id,
                    BondPaymentReceipt.portfolio_id == portfolio_id,
                    BondPaymentReceipt.id.in_(payment_ids),
                )
            )
        ).all()
        for receipt, issue, symbol, rate in receipts:
            kind = receipt.kind
            details = (
                {"coupon_percent": _number(cast(Decimal, rate))}
                if kind == "coupon"
                else {"retired_cost_basis": _number(receipt.basis_before)}
            )
            projected[(PAYMENT_RANKS[kind], receipt.id)] = {
                "kind": kind,
                "id": f"{kind}:{receipt.id}",
                "asset_type": "bond",
                "recorded_at": _stamp(receipt.recorded_at),
                "effective_on": receipt.effective_on.isoformat(),
                "symbol": symbol,
                "name": issue.issuer,
                "issue_key": issue.issue_key,
                "face": _number(receipt.credited_face),
                "cash_delta": _number(receipt.amount),
                **details,
            }
    return projected


def _owned_metal_fills(
    user_id: int, portfolio_id: int
) -> Select[tuple[Trade, MetalFillFacts, MetalObservation, str]]:
    return (
        select(Trade, MetalFillFacts, MetalObservation, Coin.symbol)
        .select_from(Trade)
        .join(
            MetalFillFacts,
            (MetalFillFacts.trade_id == Trade.id)
            & (MetalFillFacts.user_id == Trade.user_id)
            & (MetalFillFacts.portfolio_id == Trade.portfolio_id)
            & (MetalFillFacts.coin_id == Trade.coin_id)
            & (MetalFillFacts.executed_at == Trade.created_at),
        )
        .join(
            MetalObservation,
            (MetalObservation.id == MetalFillFacts.observation_id)
            & (MetalObservation.coin_id == MetalFillFacts.coin_id),
        )
        .join(Coin, Coin.id == Trade.coin_id)
        .where(
            Trade.user_id == user_id,
            Trade.portfolio_id == portfolio_id,
            Coin.asset_class == "metal",
            Coin.symbol.in_(tuple(METAL_ROSTER)),
            MetalObservation.source == "worldspotrate",
            MetalObservation.basis == WORLDSPOTRATE_DAILY_BASIS,
        )
    )


async def list_event_history(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    limit: int = 25,
    cursor: str | None = None,
    filters: HistoryFilters = DEFAULT_FILTERS,
    include_bonds: bool = False,
    include_metals: bool = False,
) -> EventHistoryPage:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("History limit must be between 1 and 100")
    user_id = portfolio.user_id
    portfolio_id = portfolio.portfolio_id
    if type(user_id) is not int or not 1 <= user_id <= MAX_ID:
        raise ValueError("Invalid History owner")
    boundary = (
        decode_cursor(
            cursor,
            expected_portfolio_id=portfolio_id,
            expected_filters=filters,
            include_bonds=include_bonds,
            include_metals=include_metals,
        )
        if cursor is not None
        else None
    )
    await validate_portfolio_read(db, portfolio)
    bond_ranks = _bond_ranks(filters) if include_bonds else ()
    metal_enabled = include_metals and _allows_metals(filters)
    if bond_ranks or metal_enabled:
        versions = (await db.scalars(text("SELECT version_num FROM public.alembic_version"))).all()
        if len(versions) != 1 or versions[0] not in SUPPORTED["portfolio"]:
            raise HTTPException(503, detail={"code": "service_unavailable"})
        if versions[0] not in SUPPORTED["bond_payment"]:
            bond_ranks = ()
        metal_enabled = metal_enabled and versions[0] in SUPPORTED["metal_daily"]
    ranks = (*LEGACY_RANKS, *bond_ranks, *((METAL_TRADE_RANK,) if metal_enabled else ()))
    if boundary is not None and boundary.kind_rank not in ranks:
        raise InvalidCursor()
    # Owner, asset and activity predicates run before the seek and lookahead.
    trade_assets = tuple(asset for asset in ("crypto", "stock") if filters.asset in ("all", asset))
    trade_events = (
        select(
            Trade.created_at.label("recorded_at"),
            literal(4).label("kind_rank"),
            Trade.id.label("source_id"),
        )
        .join(Coin, Coin.id == Trade.coin_id)
        .where(
            Trade.user_id == user_id,
            Trade.portfolio_id == portfolio_id,
            Coin.asset_class.in_(trade_assets),
            true() if filters.activity in ("all", "buy", "sell") else false(),
        )
    )
    if filters.activity in ("buy", "sell"):
        trade_events = trade_events.where(Trade.side == filters.activity)
    include_dividends = (
        true()
        if filters.asset in ("all", "stock") and filters.activity in ("all", "dividend")
        else false()
    )
    include_splits = (
        true()
        if filters.asset in ("all", "stock") and filters.activity in ("all", "split")
        else false()
    )
    metal_fills = _owned_metal_fills(user_id, portfolio_id) if metal_enabled else None
    supplemental = _bond_sources(user_id, portfolio_id, filters, bond_ranks)
    if metal_fills is not None:
        if filters.activity in ("buy", "sell"):
            metal_fills = metal_fills.where(Trade.side == filters.activity)
        supplemental.append(
            metal_fills.with_only_columns(
                MetalFillFacts.executed_at, literal(METAL_TRADE_RANK), Trade.id
            )
        )
    sources = union_all(
        trade_events,
        select(StockDividendPayment.recorded_at, literal(3), StockDividendPayment.id).where(
            StockDividendPayment.user_id == user_id,
            StockDividendPayment.portfolio_id == portfolio_id,
            include_dividends,
        ),
        select(StockOwnershipMovement.recorded_at, literal(2), StockOwnershipMovement.id).where(
            StockOwnershipMovement.user_id == user_id,
            StockOwnershipMovement.portfolio_id == portfolio_id,
            StockOwnershipMovement.cause_kind == "split",
            include_splits,
        ),
        select(StockDividendDecision.recorded_at, literal(1), StockDividendDecision.id).where(
            StockDividendDecision.user_id == user_id,
            StockDividendDecision.portfolio_id == portfolio_id,
            include_dividends,
        ),
        *supplemental,
    ).subquery("owned_events")
    stmt = select(sources)
    if boundary is not None:
        stmt = stmt.where(
            tuple_(sources.c.recorded_at, sources.c.kind_rank, sources.c.source_id)
            < tuple_(
                literal(boundary.recorded_at),
                literal(boundary.kind_rank),
                literal(boundary.source_id),
            )
        )
    stmt = stmt.order_by(
        sources.c.recorded_at.desc(), sources.c.kind_rank.desc(), sources.c.source_id.desc()
    ).limit(limit + 1)
    rows = (await db.execute(stmt)).all()
    selected = rows[:limit]
    ids = {rank: [r.source_id for r in selected if r.kind_rank == rank] for rank in ranks}
    projected: dict[tuple[int, int], Any] = {}
    if ids[4]:
        trades = (
            await db.execute(
                select(Trade, Coin, StockFillFacts, StockCatalogFillEvidence.catalog_id)
                .join(Coin, Coin.id == Trade.coin_id)
                .outerjoin(
                    StockFillFacts,
                    (StockFillFacts.trade_id == Trade.id)
                    & (StockFillFacts.user_id == user_id)
                    & (StockFillFacts.portfolio_id == portfolio_id),
                )
                .outerjoin(
                    StockCatalogFillEvidence,
                    (StockCatalogFillEvidence.trade_id == Trade.id)
                    & (StockCatalogFillEvidence.coin_id == Trade.coin_id),
                )
                .where(
                    Trade.user_id == user_id,
                    Trade.portfolio_id == portfolio_id,
                    Coin.asset_class.in_(trade_assets),
                    Trade.id.in_(ids[4]),
                )
            )
        ).all()
        for trade, coin, facts, catalog_id in trades:
            stock = coin.asset_class == "stock"
            if stock and facts is None:
                raise ValueError("Missing immutable stock fill facts")
            event = {
                "kind": "trade",
                "id": f"trade:{trade.id}",
                "recorded_at": _stamp(trade.created_at),
                "asset_type": coin.asset_class,
                "symbol": facts.symbol if stock else coin.symbol,
                "name": facts.company_name if stock else coin.name,
                "cash_delta": _number(trade.cash_delta),
                "side": trade.side,
                "quantity": _number(trade.quantity),
                "exec_price": _number(trade.exec_price),
                "fee": _number(trade.fee),
                "filled_at": _stamp(trade.created_at),
                "source": facts.source if stock else None,
                "feed": facts.feed if stock else None,
                "quote_at": _stamp(facts.event_at) if stock else None,
            }
            if catalog_id is not None:
                event["catalog_id"] = str(catalog_id)
            projected[(4, trade.id)] = event
    if ids[3]:
        payments = (
            await db.execute(
                select(
                    StockDividendPayment,
                    StockCatalogInstrument.catalog_id,
                    StockActionRevision.normalized_terms["catalog_id"],
                )
                .join(
                    StockActionRevision, StockActionRevision.id == StockDividendPayment.revision_id
                )
                .outerjoin(
                    StockCatalogInstrument,
                    StockCatalogInstrument.coin_id == StockDividendPayment.coin_id,
                )
                .where(
                    StockDividendPayment.user_id == user_id,
                    StockDividendPayment.portfolio_id == portfolio_id,
                    StockDividendPayment.id.in_(ids[3]),
                )
            )
        ).all()
        for payment, catalog_id, saved in payments:
            projected[(3, payment.id)] = _dividend(
                payment, catalog_id=catalog_id, saved_catalog_id=saved
            )
    if ids[2]:
        first = aliased(StockActionRevision)
        splits = (
            await db.execute(
                select(
                    StockOwnershipMovement,
                    StockSplitApplication,
                    StockActionRevision.normalized_terms,
                    StockCatalogInstrument.catalog_id,
                    first.normalized_terms,
                    StockCatalogListing.company_name,
                )
                .join(
                    StockSplitApplication,
                    StockSplitApplication.id == StockOwnershipMovement.application_id,
                )
                .join(
                    StockActionRevision, StockActionRevision.id == StockSplitApplication.revision_id
                )
                .outerjoin(
                    StockCatalogInstrument,
                    StockCatalogInstrument.coin_id == StockOwnershipMovement.coin_id,
                )
                .outerjoin(
                    first,
                    (first.event_id == StockSplitApplication.economic_event_id)
                    & (first.ordinal == 1)
                    & StockCatalogInstrument.catalog_id.is_not(None),
                )
                .outerjoin(
                    StockCatalogListing,
                    (StockCatalogListing.security_id == StockCatalogInstrument.catalog_id)
                    & (
                        sql_cast(StockCatalogListing.id, Text)
                        == first.normalized_terms["listing_id"].as_string()
                    ),
                )
                .where(
                    StockOwnershipMovement.user_id == user_id,
                    StockOwnershipMovement.portfolio_id == portfolio_id,
                    StockOwnershipMovement.id.in_(ids[2]),
                    StockOwnershipMovement.cause_kind == "split",
                )
            )
        ).all()
        for movement, application, terms, catalog_id, original_terms, company_name in splits:
            ratio = Fraction(Decimal(application.new_rate)) / Fraction(
                Decimal(application.old_rate)
            )
            identity = _action_identity(catalog_id, terms.get("catalog_id"))
            if catalog_id is not None:
                if original_terms is None or original_terms.get("catalog_id") != str(catalog_id):
                    raise ValueError("Missing original catalog split identity")
                symbol = original_terms["symbol"]
            else:
                symbol = terms["symbol"]
            projected[(2, movement.id)] = {
                "kind": "split",
                "id": f"split:{movement.id}",
                "recorded_at": _stamp(movement.recorded_at),
                "asset_type": "stock",
                "symbol": symbol,
                "name": company_name or symbol,
                "cash_delta": "0",
                "ratio_new": str(ratio.numerator),
                "ratio_old": str(ratio.denominator),
                "quantity_before": _number(movement.before_quantity),
                "quantity_after": _number(movement.after_quantity),
                "cost_basis_before": _number(movement.before_basis),
                "cost_basis_after": _number(movement.after_basis),
                "effective_at": _stamp(movement.economic_at),
                **identity,
            }
    if ids[1]:
        first = aliased(StockActionRevision)
        corrections = (
            await db.execute(
                select(
                    StockDividendDecision,
                    StockDividendPayment,
                    StockCatalogInstrument.catalog_id,
                    StockActionRevision.normalized_terms["catalog_id"],
                    first.normalized_terms["catalog_id"],
                )
                .join(
                    StockDividendPayment,
                    (StockDividendPayment.id == StockDividendDecision.payment_id)
                    & (StockDividendPayment.user_id == user_id)
                    & (StockDividendPayment.portfolio_id == portfolio_id),
                )
                .join(
                    StockActionRevision, StockActionRevision.id == StockDividendDecision.revision_id
                )
                .join(first, first.id == StockDividendPayment.revision_id)
                .outerjoin(
                    StockCatalogInstrument,
                    StockCatalogInstrument.coin_id == StockDividendDecision.coin_id,
                )
                .where(
                    StockDividendDecision.user_id == user_id,
                    StockDividendDecision.portfolio_id == portfolio_id,
                    StockDividendDecision.id.in_(ids[1]),
                )
            )
        ).all()
        for decision, original, catalog_id, saved, original_saved in corrections:
            projected[(1, decision.id)] = {
                "kind": "dividend_correction",
                "id": f"dividend_correction:{decision.id}",
                "recorded_at": _stamp(decision.recorded_at),
                "asset_type": "stock",
                "symbol": decision.symbol,
                "name": decision.company_name,
                "cash_delta": _number(decision.applied_delta),
                "payment_reference": f"dividend:{original.id}",
                "decision_reference": f"dividend_correction:{decision.id}",
                "outcome": decision.outcome,
                "reason": decision.reason,
                "desired_total": _number(decision.desired_total)
                if decision.desired_total is not None
                else None,
                "cumulative_applied_before": _number(decision.cumulative_applied_before),
                "proposed_delta": _number(decision.proposed_delta)
                if decision.proposed_delta is not None
                else None,
                "applied_delta": _number(decision.applied_delta),
                "terms": None if decision.outcome == "held_uncertain" else _terms(decision),
                "original": EventDividend(
                    **_dividend(original, catalog_id=catalog_id, saved_catalog_id=original_saved)
                ),
                **_action_identity(catalog_id, saved),
            }
    projected.update(await _project_bond_events(db, user_id, portfolio_id, ids))
    if metal_fills is not None and ids[METAL_TRADE_RANK]:
        fills = await db.execute(metal_fills.where(Trade.id.in_(ids[METAL_TRADE_RANK])))
        for trade, facts, mark, symbol in fills:
            executed_at = _stamp(facts.executed_at)
            projected[(METAL_TRADE_RANK, trade.id)] = {
                "kind": "metal_trade",
                "id": f"metal_trade:{trade.id}",
                "asset_type": "metal",
                "recorded_at": executed_at,
                "filled_at": executed_at,
                "symbol": symbol,
                "name": METAL_ROSTER[symbol],
                "side": trade.side,
                "quantity": format(trade.quantity, ".3f"),
                "cash_delta": format(trade.cash_delta, ".2f"),
                "mark": MetalMarkOut.from_observation(mark),
            }
    if any((row.kind_rank, row.source_id) not in projected for row in selected):
        raise ValueError("Incomplete owned History projection")
    items = [projected[(row.kind_rank, row.source_id)] for row in selected]
    next_cursor = None
    if len(rows) > limit:
        last = selected[-1]
        next_cursor = encode_cursor(
            EventHistoryCursor(
                last.recorded_at, last.kind_rank, last.source_id, portfolio_id, filters
            ),
            include_bonds=include_bonds,
            include_metals=metal_enabled,
        )
    await validate_portfolio_read(db, portfolio, final=True)
    return EventHistoryPage(items=items, next_cursor=next_cursor)
