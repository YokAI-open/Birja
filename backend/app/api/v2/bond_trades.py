"""Private bond order transport for one explicit active portfolio."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.v1.stock_trades import PrivateRoute
from app.api.v2.bonds import BondIssuePath, _admit
from app.core.deps import DbDep, OwnedActivePortfolioDep, SettingsDep, verify_csrf
from app.schemas.bond_trades import (
    BondTradeConfirmation,
    BondTradeContext,
    BondTradePreview,
    BondTradeReceipt,
    BondTradeRequest,
)
from app.services import bond_trading
from app.services.trade_math import TradeRefused


class _BondTradeRoute(PrivateRoute):
    failure_context = "bond order request"


router = APIRouter(
    prefix="/portfolios/{portfolio_id}/bonds/{issue_key}/trade",
    tags=["portfolio bond trades"],
    route_class=_BondTradeRoute,
)

_RANGE_CODES = {
    "invalid_face",
    "invalid_remaining_face",
    "insufficient_cash",
    "insufficient_face",
    "numeric_range",
}
_STATUS = dict.fromkeys(_RANGE_CODES, 422) | {"bond_not_found": 404, "receipt_unavailable": 503}


def _refusal(exc: TradeRefused, *, confirming: bool = False) -> HTTPException:
    status = _STATUS.get(exc.code, 409)
    detail = {"code": exc.code}
    if confirming and status < 500:
        detail["outcome"] = "not_filled"
    return HTTPException(status, detail=detail)


@router.get("", response_model=BondTradeContext, summary="Read an owned portfolio's bond ticket")
async def get_context(
    issue_key: BondIssuePath, portfolio: OwnedActivePortfolioDep, db: DbDep
) -> BondTradeContext:
    await _admit(db)
    try:
        return await bond_trading.context(db, portfolio=portfolio, issue_key=issue_key)
    except TradeRefused as exc:
        raise _refusal(exc) from None


@router.post(
    "/preview",
    response_model=BondTradePreview,
    dependencies=[Depends(verify_csrf)],
    summary="Preview an exact simulated bond order",
)
async def post_preview(
    issue_key: BondIssuePath,
    body: BondTradeRequest,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
    settings: SettingsDep,
) -> BondTradePreview:
    await _admit(db)
    try:
        return await bond_trading.preview(
            db, portfolio=portfolio, issue_key=issue_key, order=body, settings=settings
        )
    except TradeRefused as exc:
        raise _refusal(exc) from None


@router.post(
    "/confirm",
    response_model=BondTradeReceipt,
    status_code=201,
    dependencies=[Depends(verify_csrf)],
    summary="Confirm one previously previewed bond order",
    description="Returns 201 for a new fill or 200 for its immutable original receipt.",
)
async def post_confirm(
    issue_key: BondIssuePath,
    body: BondTradeConfirmation,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
    settings: SettingsDep,
    response: Response,
) -> BondTradeReceipt:
    await _admit(db)
    try:
        receipt, created = await bond_trading.execute(
            db, portfolio=portfolio, issue_key=issue_key, order=body, settings=settings
        )
    except TradeRefused as exc:
        raise _refusal(exc, confirming=True) from None
    if not created:
        response.status_code = 200
    return receipt


@router.get(
    "/receipts/{idempotency_key}",
    response_model=BondTradeReceipt,
    summary="Recover an original bond order receipt from the selected portfolio",
)
async def get_receipt(
    issue_key: BondIssuePath,
    idempotency_key: UUID,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
) -> BondTradeReceipt:
    await _admit(db)
    try:
        receipt = await bond_trading.lookup_receipt(
            db, portfolio=portfolio, issue_key=issue_key, idempotency_key=idempotency_key
        )
    except TradeRefused as exc:
        raise _refusal(exc) from None
    if receipt is None:
        raise HTTPException(404, detail={"code": "receipt_not_found"})
    return receipt
