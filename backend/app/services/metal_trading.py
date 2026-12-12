"""Private previews, locked settlement and original metal receipts."""

import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import cast
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.metal_bootstrap import METAL_ROSTER, lock_metal_symbol
from app.models.metal import MetalFillFacts, MetalObservation
from app.models.price import Coin
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.schemas.metal_trades import (
    MetalExecutionDetails,
    MetalTradeConfirmation,
    MetalTradeContext,
    MetalTradePreview,
    MetalTradeReceipt,
    MetalTradeRequest,
)
from app.schemas.metals import MetalMarketOut, MetalMarkOut
from app.services import metal_markets
from app.services.metal_trade_math import OUNCE, MetalProjection, project_metal_trade
from app.services.portfolios import OwnedActivePortfolio, fence_owned_active_portfolios
from app.services.stock_trading import _account, _financial
from app.services.trade_idempotency import find_user_trade, require_same_order
from app.services.trade_math import Side, TradeRefused, q2

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_PREVIEW_TTL = timedelta(seconds=45)
_ZERO = Decimal(0)


async def _market(db: AsyncSession, symbol: str, now: datetime) -> metal_markets.MetalMarketState:
    market = await metal_markets.load_metal_market(db, symbol, as_of=now)
    if market is None:
        raise _not_found()
    return market


def _not_found() -> TradeRefused:
    return TradeRefused("metal_not_found", "This metal is unavailable.")


def executable_mark(market: metal_markets.MetalMarketState) -> tuple[MetalObservation, datetime]:
    """Return the retained mark and its exclusive trading deadline."""
    mark, deadline = market.mark, market.valid_until
    if mark is None or deadline is None:
        raise TradeRefused(market.state, "Trading is currently unavailable for this metal.")
    return mark, deadline


def _eligible(market: metal_markets.MetalMarketState) -> tuple[MetalObservation, datetime]:
    mark, deadline = executable_mark(market)
    return mark, min(deadline, market.as_of + _PREVIEW_TTL)


def _sign_preview(
    portfolio: OwnedActivePortfolio,
    order: MetalTradeRequest,
    market: metal_markets.MetalMarketState,
    mark: MetalObservation,
    balances: tuple[Decimal, Decimal, Decimal],
    settings: Settings,
    deadline: datetime,
) -> str:
    elapsed = deadline - _EPOCH
    micros = (elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
    fields = [
        "birja-metal-preview-v1",
        portfolio.user_id,
        portfolio.portfolio_id,
        market.symbol,
        order.side,
        format(order.quantity, "f"),
        market.review_revision,
        MetalMarkOut.from_observation(mark).model_dump(mode="json"),
        [format(value.normalize(), "f") for value in balances],
        micros,
    ]
    message = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    signature = hmac.new(
        settings.jwt_secret.get_secret_value().encode(), message.encode(), "sha256"
    )
    return f"{micros}.{signature.hexdigest()}"


def _details(
    portfolio_id: int,
    symbol: str,
    side: Side,
    quantity: Decimal,
    mark: MetalObservation,
    money: MetalProjection,
) -> MetalExecutionDetails:
    return MetalExecutionDetails(
        portfolio_id=str(portfolio_id),
        symbol=symbol,
        name=METAL_ROSTER[symbol],
        side=side,
        quantity=quantity.quantize(OUNCE),
        cash_before=q2(money.cash_before),
        cash_delta=q2(money.cash_delta),
        cash_after=q2(money.cash_after),
        quantity_before=money.quantity_before.quantize(OUNCE),
        quantity_after=money.quantity_after.quantize(OUNCE),
        mark=MetalMarkOut.from_observation(mark),
    )


async def context(
    db: AsyncSession, *, portfolio: OwnedActivePortfolio, symbol: str
) -> MetalTradeContext:
    market = await _market(db, symbol, metal_markets.metal_clock())
    cash, held, _ = await _financial(db, portfolio, market.coin_id)
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    return MetalTradeContext(
        portfolio_id=str(portfolio.portfolio_id),
        metal=MetalMarketOut.from_state(market),
        cash=q2(cash),
        held_quantity=held.quantize(OUNCE),
    )


async def preview(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    symbol: str,
    order: MetalTradeRequest,
    settings: Settings,
) -> MetalTradePreview:
    market = await _market(db, symbol, metal_markets.metal_clock())
    balances = await _financial(db, portfolio, market.coin_id)
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    mark, deadline = _eligible(market)
    cash, held, basis = balances
    money = project_metal_trade(
        side=order.side,
        quantity=order.quantity,
        price=mark.price,
        cash=cash,
        held=held,
        basis=basis,
    )
    return MetalTradePreview(
        **_details(
            portfolio.portfolio_id, symbol, order.side, order.quantity, mark, money
        ).model_dump(),
        preview_token=_sign_preview(portfolio, order, market, mark, balances, settings, deadline),
        as_of=market.as_of,
        valid_until=deadline,
    )


def _receipt(
    trade: Trade, facts: MetalFillFacts, symbol: str, mark: MetalObservation
) -> MetalTradeReceipt:
    money = MetalProjection(
        facts.cash_before,
        trade.cash_delta,
        facts.cash_after,
        facts.quantity_before,
        facts.quantity_after,
        facts.basis_before,
        facts.basis_after,
    )
    details = _details(
        trade.portfolio_id, symbol, cast(Side, trade.side), trade.quantity, mark, money
    )
    return MetalTradeReceipt(
        **details.model_dump(),
        trade_id=str(trade.id),
        idempotency_key=trade.idempotency_key,
        executed_at=facts.executed_at,
    )


async def _coin_id(db: AsyncSession, symbol: str) -> int | None:
    statement = select(Coin.id).where(Coin.asset_class == "metal", Coin.symbol == symbol)
    return (await db.scalars(statement)).one_or_none()


async def _stored_receipt(
    db: AsyncSession, trade: Trade, symbol: str
) -> tuple[MetalTradeReceipt, str]:
    row = (
        await db.execute(
            select(MetalFillFacts, MetalObservation)
            .join(MetalObservation, MetalObservation.id == MetalFillFacts.observation_id)
            .where(MetalFillFacts.trade_id == trade.id)
        )
    ).one_or_none()
    if row is None:
        raise TradeRefused("receipt_unavailable", "The original metal receipt is unavailable.")
    facts, observation = row
    return _receipt(trade, facts, symbol, observation), facts.confirmation_digest


async def lookup_receipt(
    db: AsyncSession, *, portfolio: OwnedActivePortfolio, symbol: str, idempotency_key: UUID
) -> MetalTradeReceipt | None:
    await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
    prior = await find_user_trade(db, portfolio.user_id, idempotency_key)
    if (
        prior is None
        or prior.portfolio_id != portfolio.portfolio_id
        or prior.coin_id != await _coin_id(db, symbol)
    ):
        return None
    receipt, _ = await _stored_receipt(db, prior, symbol)
    return receipt


def _confirmation_digest(order: MetalTradeConfirmation) -> str:
    return sha256(order.preview_token.encode()).hexdigest()


async def _original_receipt(
    db: AsyncSession,
    portfolio: OwnedActivePortfolio,
    symbol: str,
    order: MetalTradeConfirmation,
    prior: Trade,
) -> MetalTradeReceipt:
    require_same_order(
        prior,
        same_instrument=prior.coin_id == await _coin_id(db, symbol),
        side=order.side,
        kind="quantity",
        value=order.quantity,
        portfolio_id=portfolio.portfolio_id,
    )
    receipt, digest = await _stored_receipt(db, prior, symbol)
    if not hmac.compare_digest(digest, _confirmation_digest(order)):
        raise TradeRefused("idempotency_conflict", "This key confirms a different metal preview.")
    return receipt


async def _book(
    db: AsyncSession,
    account: Account,
    holding: Holding | None,
    mark: MetalObservation,
    money: MetalProjection,
    order: MetalTradeConfirmation,
    now: datetime,
    symbol: str,
) -> MetalTradeReceipt:
    if holding is None:
        holding = Holding(portfolio_id=account.id, user_id=account.user_id, coin_id=mark.coin_id)
        db.add(holding)
    holding.quantity, holding.cost_basis = money.quantity_after, money.basis_after
    account.cash = money.cash_after
    trade = Trade(
        portfolio_id=account.id,
        user_id=account.user_id,
        coin_id=mark.coin_id,
        side=order.side,
        input_kind="quantity",
        input_value=order.quantity,
        quantity=order.quantity,
        mid_price=mark.price,
        exec_price=mark.price,
        fee=_ZERO,
        cash_delta=money.cash_delta,
        cash_after=money.cash_after,
        price_as_of=mark.observed_at,
        created_at=now,
        idempotency_key=order.idempotency_key,
    )
    db.add(trade)
    await db.flush()
    facts = MetalFillFacts(
        trade_id=trade.id,
        portfolio_id=account.id,
        coin_id=mark.coin_id,
        user_id=account.user_id,
        observation_id=mark.id,
        confirmation_digest=_confirmation_digest(order),
        executed_at=now,
        cash_before=money.cash_before,
        cash_after=money.cash_after,
        quantity_before=money.quantity_before,
        quantity_after=money.quantity_after,
        basis_before=money.basis_before,
        basis_after=money.basis_after,
    )
    db.add(facts)
    await db.flush()
    await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    return _receipt(trade, facts, symbol, mark)


def _expired() -> TradeRefused:
    return TradeRefused("preview_expired", "This preview expired. Preview the order again.")


async def execute(
    db: AsyncSession,
    *,
    portfolio: OwnedActivePortfolio,
    symbol: str,
    order: MetalTradeConfirmation,
    settings: Settings,
) -> tuple[MetalTradeReceipt, bool]:
    """Settle a confirmed order once, with exact replay before market checks."""
    try:
        account = await _account(db, portfolio, lock=True)
        if symbol not in METAL_ROSTER:
            raise _not_found()
        prior = await find_user_trade(db, portfolio.user_id, order.idempotency_key)
        if prior is not None:
            receipt = await _original_receipt(db, portfolio, symbol, order, prior)
            await db.rollback()
            return receipt, False

        # All metal writers share this lock. The collector and review publisher
        # take only symbol locks, and never wait for a portfolio cash lock.
        await lock_metal_symbol(db, symbol)
        now = metal_markets.metal_clock()
        deadline = _EPOCH + timedelta(microseconds=int(order.preview_token.partition(".")[0]))
        if now >= deadline:
            raise _expired()
        market = await _market(db, symbol, now)
        mark, max_deadline = _eligible(market)
        if deadline > max_deadline:
            raise _expired()
        holding = await db.scalar(
            select(Holding)
            .where(
                Holding.portfolio_id == account.id,
                Holding.user_id == account.user_id,
                Holding.coin_id == mark.coin_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        held, basis = (_ZERO, _ZERO) if holding is None else (holding.quantity, holding.cost_basis)
        balances = (account.cash, held, basis)
        expected = _sign_preview(portfolio, order, market, mark, balances, settings, deadline)
        if not hmac.compare_digest(expected, order.preview_token):
            raise TradeRefused("preview_changed", "The order changed. Preview and review it again.")
        executed_at = metal_markets.metal_clock()
        if executed_at >= deadline:
            raise _expired()
        money = project_metal_trade(
            side=order.side,
            quantity=order.quantity,
            price=mark.price,
            cash=account.cash,
            held=held,
            basis=basis,
        )
        receipt = await _book(db, account, holding, mark, money, order, executed_at, symbol)
        if metal_markets.metal_clock() >= deadline:
            raise _expired()
        await db.commit()
        return receipt, True
    except IntegrityError as exc:
        await db.rollback()
        original = getattr(exc.orig, "__cause__", None)
        if getattr(original, "constraint_name", None) != "uq_trades_user_idempotency_key":
            raise
        try:
            await fence_owned_active_portfolios(db, portfolio.user_id, [portfolio.portfolio_id])
            # The named constraint guarantees a committed, retained trade.
            raced = (
                await db.scalars(
                    select(Trade).where(
                        Trade.user_id == portfolio.user_id,
                        Trade.idempotency_key == order.idempotency_key,
                    )
                )
            ).one()
            return await _original_receipt(db, portfolio, symbol, order, raced), False
        finally:
            await db.rollback()
    except BaseException:
        await db.rollback()
        raise
