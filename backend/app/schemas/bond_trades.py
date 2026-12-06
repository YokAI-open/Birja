"""Exact decimal-wire contracts for orders in an explicit active portfolio."""

import re
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BeforeValidator, Field

from app.schemas.bonds import BondMarketOut, BondMarkOut
from app.schemas.stock_trades import Contract, Identifier, Money
from app.services.trade_math import Side


def _face(value: object) -> Decimal:
    if not isinstance(value, str) or re.fullmatch(r"[1-9][0-9]{0,11}(?:\.0{1,8})?", value) is None:
        raise ValueError("Face must be a positive whole USD amount, written as a decimal string.")
    return Decimal(value).to_integral_value()


BondFace = Annotated[Money, BeforeValidator(_face)]


class BondTradeRequest(Contract):
    side: Side
    face: BondFace


class BondTradeConfirmation(BondTradeRequest):
    preview_token: Annotated[str, Field(pattern=r"^[0-9]{1,16}\.[a-f0-9]{64}$", strict=True)]
    idempotency_key: UUID


class BondTradeContext(Contract):
    portfolio_id: Identifier
    bond: BondMarketOut
    cash: Money
    held_face: Money
    valid_until: AwareDatetime | None


class BondTradePrice(BondMarkOut):
    dirty_per_100: Money
    accrued_per_100: Money


class BondExecutionDetails(Contract):
    portfolio_id: Identifier
    issue_key: str
    issuer: str
    side: Side
    face: Money
    clean_amount: Money
    accrued_interest: Money
    total: Money
    cash_before: Money
    cash_delta: Money
    cash_after: Money
    face_before: Money
    face_after: Money
    price: BondTradePrice


class BondTradePreview(BondExecutionDetails):
    preview_token: str
    valid_until: AwareDatetime


class BondTradeReceipt(BondExecutionDetails):
    trade_id: Identifier
    idempotency_key: UUID
    executed_at: AwareDatetime
