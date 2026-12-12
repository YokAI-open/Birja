"""Exact private wire contracts for an owned portfolio's metal orders."""

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BeforeValidator, Field

from app.schemas.metals import MetalMarketOut, MetalMarkOut
from app.schemas.stock_trades import Contract, Identifier, Money
from app.services.metal_trade_math import parse_metal_quantity
from app.services.trade_math import Side


class MetalTradeRequest(Contract):
    side: Side
    quantity: Annotated[Money, BeforeValidator(parse_metal_quantity)]


class MetalTradeConfirmation(MetalTradeRequest):
    preview_token: Annotated[str, Field(pattern=r"^[0-9]{1,16}\.[a-f0-9]{64}$", strict=True)]
    idempotency_key: UUID


class MetalTradeContext(Contract):
    portfolio_id: Identifier
    metal: MetalMarketOut
    cash: Money
    held_quantity: Money


class MetalExecutionDetails(Contract):
    portfolio_id: Identifier
    symbol: str
    name: str
    side: Side
    quantity: Money
    cash_before: Money
    cash_delta: Money
    cash_after: Money
    quantity_before: Money
    quantity_after: Money
    mark: MetalMarkOut


class MetalTradePreview(MetalExecutionDetails):
    preview_token: str
    as_of: AwareDatetime
    valid_until: AwareDatetime


class MetalTradeReceipt(MetalExecutionDetails):
    trade_id: Identifier
    idempotency_key: UUID
    executed_at: AwareDatetime
