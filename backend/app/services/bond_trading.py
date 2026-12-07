"""Private bond previews and atomic idempotent settlement in the shared portfolio."""

from __future__ import annotations

import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import cast
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.bond import BondFillFacts, BondInputVersion, BondIssue
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.schemas.bond_trades import (
    BondExecutionDetails,
    BondTradeConfirmation,
    BondTradeContext,
    BondTradePreview,
    BondTradePrice,
    BondTradeReceipt,
    BondTradeRequest,
)
from app.schemas.bonds import BondMarketOut
from app.services import bond_markets
from app.services.bond_authority import NEW_YORK, lock_bond_issue
from app.services.bond_qualification import PriceModel
from app.services.bond_trade_math import BondProjection, bond_amounts, project_bond_trade
from app.services.portfolios import OwnedActivePortfolio, fence_owned_active_portfolios
from app.services.stock_trading import _account, _financial
from app.services.trade_idempotency import find_user_trade, require_same_order
from app.services.trade_math import Side, TradeRefused, q2

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_PREVIEW_TTL = timedelta(seconds=45)
_ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class _Projection:
    details: BondExecutionDetails
    money: BondProjection
    version: BondInputVersion
    valid_until: datetime
    contract_review_id: int | None


def _project(
    market: bond_markets.BondMarketState,
    portfolio: OwnedActivePortfolio,
    order: BondTradeRequest,
    cash: Decimal,
    face: Decimal,
    basis: Decimal,
) -> _Projection:
    if market.decision != "open":
        raise TradeRefused(market.decision, "Trading is currently unavailable for this bond.")
    packet, price, version = market.packet, market.qualification.price, market.version
    valid_until = market.valid_until
    if packet is None or price is None or version is None or valid_until is None:
        raise TradeRefused("quote_unavailable", "A current bond price is unavailable.")
    money = project_bond_trade(
        packet.issue.terms,
        price,
        side=order.side,
        face=order.face,
        cash=cash,
        held=face,
        basis=basis,
    )
    details = BondExecutionDetails(
        portfolio_id=str(portfolio.portfolio_id),
        issue_key=market.issue.issue_key,
        issuer=market.issue.issuer,
        side=order.side,
        face=order.face,
        clean_amount=money.amounts.clean_amount,
        accrued_interest=money.amounts.accrued_interest,
        total=money.amounts.total,
        cash_before=q2(money.cash_before),
        cash_delta=money.cash_delta,
        cash_after=q2(money.cash_after),
        face_before=money.face_before.to_integral_value(),
        face_after=money.face_after.to_integral_value(),
        price=BondTradePrice(
            price_kind=price.price_kind,
            model_version=price.model_version,
            clean_per_100=price.clean_per_100,
            dirty_per_100=price.dirty_per_100,
            accrued_per_100=price.accrued_per_100,
            source_id=version.source_id,
            observed_on=version.observed_on,
            valuation_date=price.valuation_date,
        ),
    )
    return _Projection(
        details,
        money,
        version,
        min(valid_until, market.as_of + _PREVIEW_TTL),
        market.contract_review_id,
    )


def _token(
    projection: _Projection,
    portfolio: OwnedActivePortfolio,
    settings: Settings,
    deadline: datetime,
) -> str:
    elapsed = deadline - _EPOCH
    micros = (elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
    version = projection.version
    fields = [
        "birja-bond-preview-v1",
        portfolio.user_id,
        micros,
        version.id,
        version.digest,
        projection.details.model_dump(mode="json"),
    ]
    if projection.contract_review_id is not None:
        fields[0] = "birja-bond-preview-v2"
        fields.append(projection.contract_review_id)
    message = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    signature = hmac.new(
        settings.jwt_secret.get_secret_value().encode(), message.encode(), "sha256"
    )
    return f"{micros}.{signature.hexdigest()}"


async def _market(
    db: AsyncSession, issue_key: str, as_of: datetime
) -> bond_markets.BondMarketState:
    state = await bond_markets.load_bond_market_state(db, issue_key, as_of=as_of)
    if state is None:
        raise TradeRefused("bond_not_found", "This bond is unavailable.")
    return state


async def context(
    db: AsyncSession, *, portfolio: OwnedActivePortfolio, issue_key: str
) -> BondTradeContext:
    state = await _market(db, issue_key, bond_markets.bond_clock())
    cash, face, _ = await _financial(db, portfolio, state.issue.coin_id)
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    return BondTradeContext(
        portfolio_id=str(portfolio.portfolio_id),
        bond=BondMarketOut.from_state(state),
        cash=q2(cash),
        held_face=face.to_integral_value(),
        valid_until=state.valid_until,
    )


async def preview(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    issue_key: str,
    order: BondTradeRequest,
    settings: Settings,
) -> BondTradePreview:
    market = await _market(db, issue_key, bond_markets.bond_clock())
    cash, face, basis = await _financial(db, portfolio, market.issue.coin_id)
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    projection = _project(market, portfolio, order, cash, face, basis)
    return BondTradePreview(
        **projection.details.model_dump(),
        preview_token=_token(projection, portfolio, settings, projection.valid_until),
        valid_until=projection.valid_until,
    )


def _receipt(
    trade: Trade, facts: BondFillFacts, issue: BondIssue, version: BondInputVersion
) -> BondTradeReceipt:
    amounts = bond_amounts(facts.clean_per_100, facts.dirty_per_100, trade.quantity)
    return BondTradeReceipt(
        trade_id=str(trade.id),
        idempotency_key=trade.idempotency_key,
        executed_at=facts.executed_at,
        portfolio_id=str(trade.portfolio_id),
        issue_key=issue.issue_key,
        issuer=issue.issuer,
        side=cast(Side, trade.side),
        face=trade.quantity.to_integral_value(),
        clean_amount=amounts.clean_amount,
        accrued_interest=amounts.accrued_interest,
        total=amounts.total,
        cash_before=q2(facts.cash_before),
        cash_delta=q2(trade.cash_delta),
        cash_after=q2(facts.cash_after),
        face_before=facts.face_before.to_integral_value(),
        face_after=facts.face_after.to_integral_value(),
        price=BondTradePrice(
            price_kind="modeled",
            model_version=cast(PriceModel, version.model_version),
            clean_per_100=facts.clean_per_100,
            dirty_per_100=facts.dirty_per_100,
            accrued_per_100=facts.accrued_per_100,
            source_id=version.source_id,
            observed_on=version.observed_on,
            valuation_date=facts.executed_at.astimezone(NEW_YORK).date(),
        ),
    )


async def _stored_receipt(
    db: AsyncSession, trade: Trade, issue: BondIssue
) -> tuple[BondTradeReceipt, str]:
    row = (
        await db.execute(
            select(BondFillFacts, BondInputVersion)
            .join(BondInputVersion, BondInputVersion.id == BondFillFacts.input_version_id)
            .where(BondFillFacts.trade_id == trade.id, BondFillFacts.issue_id == issue.id)
        )
    ).one_or_none()
    if row is None:
        raise TradeRefused("receipt_unavailable", "The original bond receipt is unavailable.")
    facts, version = row
    return _receipt(trade, facts, issue, version), facts.confirmation_digest


async def lookup_receipt(
    db: AsyncSession, *, portfolio: OwnedActivePortfolio, issue_key: str, idempotency_key: UUID
) -> BondTradeReceipt | None:
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    prior = await find_user_trade(db, portfolio.user_id, idempotency_key)
    if prior is None or prior.portfolio_id != portfolio.portfolio_id:
        return None
    issue = await db.scalar(select(BondIssue).where(BondIssue.issue_key == issue_key))
    if issue is None or prior.coin_id != issue.coin_id:
        return None
    receipt, _ = await _stored_receipt(db, prior, issue)
    return receipt


def _confirmation_digest(order: BondTradeConfirmation) -> str:
    return sha256(order.preview_token.encode()).hexdigest()


async def _original_receipt(
    db: AsyncSession,
    portfolio: OwnedActivePortfolio,
    issue: BondIssue,
    order: BondTradeConfirmation,
    prior: Trade,
) -> BondTradeReceipt:
    require_same_order(
        prior,
        same_instrument=prior.coin_id == issue.coin_id,
        side=order.side,
        kind="quantity",
        value=order.face,
        portfolio_id=portfolio.portfolio_id,
    )
    receipt, confirmation = await _stored_receipt(db, prior, issue)
    if not hmac.compare_digest(confirmation, _confirmation_digest(order)):
        raise TradeRefused("idempotency_conflict", "This key confirms a different bond preview.")
    return receipt


async def _book(
    db: AsyncSession,
    account: Account,
    issue: BondIssue,
    holding: Holding | None,
    projection: _Projection,
    order: BondTradeConfirmation,
    now: datetime,
) -> BondTradeReceipt:
    money = projection.money
    version = projection.version
    if holding is None:
        holding = Holding(portfolio_id=account.id, user_id=account.user_id, coin_id=issue.coin_id)
        db.add(holding)
    holding.quantity, holding.cost_basis = money.face_after, money.basis_after
    account.cash = money.cash_after
    trade = Trade(
        portfolio_id=account.id,
        user_id=account.user_id,
        coin_id=issue.coin_id,
        side=order.side,
        input_kind="quantity",
        input_value=order.face,
        quantity=order.face,
        mid_price=money.mid_price,
        exec_price=money.exec_price,
        fee=_ZERO,
        cash_delta=money.cash_delta,
        cash_after=money.cash_after,
        price_as_of=datetime.combine(version.observed_on, time.min, UTC),
        idempotency_key=order.idempotency_key,
        created_at=now,
    )
    db.add(trade)
    await db.flush()
    price = projection.details.price
    facts = BondFillFacts(
        trade_id=trade.id,
        portfolio_id=account.id,
        coin_id=issue.coin_id,
        user_id=account.user_id,
        issue_id=issue.id,
        input_version_id=version.id,
        confirmation_digest=_confirmation_digest(order),
        executed_at=now,
        clean_per_100=price.clean_per_100,
        accrued_per_100=price.accrued_per_100,
        dirty_per_100=price.dirty_per_100,
        cash_before=money.cash_before,
        cash_after=money.cash_after,
        face_before=money.face_before,
        face_after=money.face_after,
        basis_before=money.basis_before,
        basis_after=money.basis_after,
    )
    db.add(facts)
    await db.flush()
    await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    return _receipt(trade, facts, issue, version)


def _expired() -> TradeRefused:
    return TradeRefused("preview_expired", "This preview expired. Preview the order again.")


async def execute(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    issue_key: str,
    order: BondTradeConfirmation,
    settings: Settings,
) -> tuple[BondTradeReceipt, bool]:
    """Settle once, or replay the exact saved confirmation under active ownership."""
    try:
        await lock_bond_issue(db, issue_key)
        account = await _account(db, portfolio, lock=True)
        issue = await db.scalar(select(BondIssue).where(BondIssue.issue_key == issue_key))
        if issue is None:
            raise TradeRefused("bond_not_found", "This bond is unavailable.")
        prior = await find_user_trade(db, portfolio.user_id, order.idempotency_key)
        if prior is not None:
            receipt = await _original_receipt(db, portfolio, issue, order, prior)
            await db.rollback()
            return receipt, False
        holding = await db.scalar(
            select(Holding)
            .where(Holding.portfolio_id == account.id, Holding.coin_id == issue.coin_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        now = bond_markets.bond_clock()
        market = await _market(db, issue_key, now)
        projection = _project(
            market,
            portfolio,
            order,
            account.cash,
            holding.quantity if holding is not None else _ZERO,
            holding.cost_basis if holding is not None else _ZERO,
        )
        deadline = _EPOCH + timedelta(microseconds=int(order.preview_token.partition(".")[0]))
        if now >= deadline or deadline > projection.valid_until:
            raise _expired()
        expected = _token(projection, portfolio, settings, deadline)
        if not hmac.compare_digest(expected, order.preview_token):
            raise TradeRefused("preview_changed", "The order changed. Preview and review it again.")
        receipt = await _book(db, account, issue, holding, projection, order, now)
        if bond_markets.bond_clock() >= deadline:
            raise _expired()
        await db.commit()
        return receipt, True
    except IntegrityError as exc:
        await db.rollback()
        original = getattr(exc.orig, "__cause__", None)
        if getattr(original, "constraint_name", None) == "uq_trades_user_idempotency_key":
            try:
                await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
                issue = (
                    await db.scalars(select(BondIssue).where(BondIssue.issue_key == issue_key))
                ).one()
                # The unique constraint refers to a committed, immutable trade.
                prior = (
                    await db.scalars(
                        select(Trade).where(
                            Trade.user_id == portfolio.user_id,
                            Trade.idempotency_key == order.idempotency_key,
                        )
                    )
                ).one()
                return await _original_receipt(db, portfolio, issue, order, prior), False
            finally:
                await db.rollback()
        raise
    except BaseException:
        await db.rollback()
        raise
