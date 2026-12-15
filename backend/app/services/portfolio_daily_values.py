"""Forward-only private portfolio valuations from the current statement."""

import asyncio
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import groupby
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Result, and_, bindparam, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import MarketValuationSettings
from app.db.schema_contract import SUPPORTED, SchemaAdmissionError, require_schema
from app.models.portfolio_daily_value import PortfolioDailyMetalValue, PortfolioDailyValue
from app.models.price import Coin
from app.models.trade import Trade
from app.models.user import Account
from app.schemas.portfolio_daily_values import (
    PortfolioDailyHistory,
    PortfolioDailyMetalHolding,
    PortfolioDailyPoint,
    PortfolioDailySeries,
)
from app.services.portfolio import load_daily_portfolio_snapshot
from app.services.portfolios import fence_owned_active_portfolios

_APPEND_DAILY_VALUE = text("""
    SELECT public.append_portfolio_daily_value(
        :owner_id, :portfolio_id, :utc_day, :captured_at, :starting_cash,
        :total_value, :valuation_complete, :metals
    )
""").bindparams(bindparam("metals", type_=JSONB))


def utc_now() -> datetime:
    return datetime.now(UTC)


def capture_window_day(at: datetime) -> date | None:
    at = at.astimezone(UTC)
    return at.date() if at.hour >= 22 else None


def _daily_parameter(value: Decimal | int | str | None) -> str | None:
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value) if value is not None else None


async def capture_portfolio_daily_value(
    db: AsyncSession,
    *,
    owner_id: int,
    portfolio_id: int,
    expected_day: date,
    settings: MarketValuationSettings,
    clock: Callable[[], datetime] = utc_now,
) -> bool:
    """Append the first complete or incomplete observation for this UTC day."""
    if capture_window_day(clock()) != expected_day:
        return False
    snapshot = await load_daily_portfolio_snapshot(
        db, owner_id=owner_id, portfolio_id=portfolio_id, settings=settings, clock=clock
    )
    if snapshot is None or capture_window_day(snapshot.valued_at) != expected_day:
        return False
    starting_cash = (
        await db.execute(
            select(Account.starting_cash).where(
                Account.id == portfolio_id, Account.user_id == owner_id
            )
        )
    ).scalar_one()
    append_at = clock()
    if capture_window_day(append_at) != expected_day:
        return False
    if snapshot.metal_aware:
        # A mark can expire while the final read waits. Leave this day open so
        # the scheduler can retry with a new, possibly incomplete statement.
        if any(
            holding.metal_mark is not None
            and holding.metal_mark.valid_until is not None
            and holding.metal_mark.valid_until <= append_at
            for holding in snapshot.holdings
        ):
            return False
        metals = [
            {field: _daily_parameter(value) for field, value in asdict(holding).items()}
            for holding in snapshot.metal_holdings
        ]
        return (
            await db.scalar(
                _APPEND_DAILY_VALUE,
                {
                    "owner_id": owner_id,
                    "portfolio_id": portfolio_id,
                    "utc_day": expected_day,
                    "captured_at": snapshot.valued_at.astimezone(UTC),
                    "starting_cash": starting_cash,
                    "total_value": snapshot.total_value,
                    "valuation_complete": snapshot.valuation_complete,
                    "metals": metals,
                },
            )
            is True
        )
    return (
        await db.scalar(
            insert(PortfolioDailyValue)
            .values(
                portfolio_id=portfolio_id,
                user_id=owner_id,
                utc_day=expected_day,
                captured_at=snapshot.valued_at.astimezone(UTC),
                starting_cash=starting_cash,
                total_value=snapshot.total_value,
                valuation_complete=snapshot.valuation_complete,
            )
            .on_conflict_do_nothing(index_elements=["portfolio_id", "utc_day"])
            .returning(PortfolioDailyValue.portfolio_id)
        )
        is not None
    )


async def read_portfolio_daily_history(
    db: AsyncSession,
    *,
    owner_id: int,
    clock: Callable[[], datetime] = utc_now,
    show_stock_values: bool = True,
) -> PortfolioDailyHistory:
    end_day = clock().astimezone(UTC).date()
    start_day = end_day - timedelta(days=29)
    daily = PortfolioDailyValue
    roots = (
        select(Account.id, Account.user_id)
        .where(Account.user_id == owner_id, Account.closed_at.is_(None))
        .order_by(Account.id)
        .limit(10)
        .cte("owned_daily_roots")
    )
    daily_match = [
        daily.portfolio_id == roots.c.id,
        daily.user_id == roots.c.user_id,
        daily.utc_day.between(start_day, end_day),
    ]
    if not show_stock_values:
        # A combined observation cannot be separated from its original stock valuation.
        stock_trades = (
            select(Trade.id)
            .join(Coin, Coin.id == Trade.coin_id)
            .where(
                Trade.portfolio_id == roots.c.id,
                Trade.user_id == roots.c.user_id,
                Coin.asset_class == "stock",
            )
        )
        daily_match.append(~stock_trades.exists())
    portfolios: list[PortfolioDailySeries] = []
    try:
        async with asyncio.timeout(5):
            revision = await require_schema(await db.connection(), consumer="portfolio_daily")
            metal_aware = revision in SUPPORTED["metal_daily"]
            visible = (
                select(
                    roots.c.id,
                    daily.utc_day,
                    daily.captured_at,
                    daily.total_value,
                    daily.valuation_complete,
                )
                .select_from(roots)
                .outerjoin(daily, and_(*daily_match))
                .order_by(roots.c.id, daily.utc_day)
            )
            rows: Result[Any]
            if metal_aware:
                metal = PortfolioDailyMetalValue
                rows = await db.execute(
                    visible.add_columns(
                        Coin.symbol,
                        metal.quantity,
                        metal.cost_basis,
                        metal.current_value,
                        metal.unrealized_pl,
                        metal.unrealized_pl_percent,
                        metal.allocation_percent,
                        metal.unavailable_reason,
                    )
                    .outerjoin(metal, metal.daily_value_id == daily.id)
                    .outerjoin(Coin, and_(Coin.id == metal.coin_id, Coin.asset_class == "metal"))
                    .order_by(Coin.sort_order, Coin.id)
                )
            else:
                rows = await db.execute(visible)
            for root, root_rows in groupby(rows, key=lambda row: row.id):
                series: list[PortfolioDailyPoint] = []
                for day, point_rows in groupby(root_rows, key=lambda row: row.utc_day):
                    if day is None:
                        continue
                    related = list(point_rows)
                    point = related[0]
                    holdings = [
                        PortfolioDailyMetalHolding(
                            symbol=row.symbol,
                            quantity=row.quantity,
                            cost_basis=row.cost_basis,
                            current_value=row.current_value,
                            unrealized_pl=row.unrealized_pl,
                            unrealized_pl_percent=row.unrealized_pl_percent,
                            allocation_percent=row.allocation_percent,
                            unavailable_reason=row.unavailable_reason,
                        )
                        for row in related
                        if metal_aware and row.symbol is not None
                    ]
                    series.append(
                        PortfolioDailyPoint(
                            utc_day=day,
                            captured_at=point.captured_at.astimezone(UTC),
                            total_value=point.total_value,
                            valuation_complete=point.valuation_complete,
                            metal_holdings=holdings or None,
                        )
                    )
                portfolios.append(PortfolioDailySeries(portfolio_id=root, points=series))
            await fence_owned_active_portfolios(
                db, owner_id, [portfolio.portfolio_id for portfolio in portfolios]
            )
    except SchemaAdmissionError, SQLAlchemyError, TimeoutError:
        raise HTTPException(503, detail={"code": "service_unavailable"}) from None
    return PortfolioDailyHistory(
        start_day=start_day,
        end_day=end_day,
        portfolios=portfolios,
    )
