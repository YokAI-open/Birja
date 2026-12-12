"""Private previews, confirmation and receipts for one active portfolio."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.v1.stock_trades import PrivateRoute
from app.api.v2.metals import MetalSymbolPath, _admit
from app.core.deps import DbDep, OwnedActivePortfolioDep, SettingsDep, verify_csrf
from app.schemas.metal_trades import (
    MetalTradeConfirmation,
    MetalTradeContext,
    MetalTradePreview,
    MetalTradeReceipt,
    MetalTradeRequest,
)
from app.services import metal_trading
from app.services.trade_math import TradeRefused


class _MetalTradeRoute(PrivateRoute):
    failure_context = "metal order request"


router = APIRouter(
    prefix="/portfolios/{portfolio_id}/metals/{symbol}/trade",
    tags=["portfolio metal trades"],
    route_class=_MetalTradeRoute,
)

_STATUS = dict.fromkeys(
    {
        "invalid_quantity",
        "insufficient_cash",
        "insufficient_quantity",
        "numeric_range",
        "zero_cent",
    },
    422,
) | {"metal_not_found": 404, "receipt_unavailable": 503}


def _refusal(exc: TradeRefused, *, confirming: bool = False) -> HTTPException:
    status = _STATUS.get(exc.code, 409)
    detail = {"code": exc.code}
    if confirming and status < 500:
        detail["outcome"] = "not_filled"
    return HTTPException(status, detail=detail)


@router.get(
    "", response_model=MetalTradeContext, summary="Read the selected portfolio's metal ticket"
)
async def get_context(
    symbol: MetalSymbolPath, portfolio: OwnedActivePortfolioDep, db: DbDep
) -> MetalTradeContext:
    await _admit(db)
    try:
        return await metal_trading.context(db, portfolio=portfolio, symbol=symbol)
    except TradeRefused as exc:
        raise _refusal(exc) from None


@router.post(
    "/preview",
    response_model=MetalTradePreview,
    dependencies=[Depends(verify_csrf)],
    summary="Preview an exact simulated metal order",
)
async def post_preview(
    symbol: MetalSymbolPath,
    body: MetalTradeRequest,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
    settings: SettingsDep,
) -> MetalTradePreview:
    await _admit(db)
    try:
        return await metal_trading.preview(
            db, portfolio=portfolio, symbol=symbol, order=body, settings=settings
        )
    except TradeRefused as exc:
        raise _refusal(exc) from None


@router.post(
    "/confirm",
    response_model=MetalTradeReceipt,
    status_code=201,
    dependencies=[Depends(verify_csrf)],
    summary="Confirm one previously previewed metal order",
    description="Returns 201 for a new fill or 200 for its immutable original receipt.",
)
async def post_confirm(
    symbol: MetalSymbolPath,
    body: MetalTradeConfirmation,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
    settings: SettingsDep,
    response: Response,
) -> MetalTradeReceipt:
    await _admit(db)
    try:
        receipt, created = await metal_trading.execute(
            db, portfolio=portfolio, symbol=symbol, order=body, settings=settings
        )
    except TradeRefused as exc:
        raise _refusal(exc, confirming=True) from None
    if not created:
        response.status_code = 200
    return receipt


@router.get(
    "/receipts/{idempotency_key}",
    response_model=MetalTradeReceipt,
    summary="Recover an original metal receipt from the selected portfolio",
)
async def get_receipt(
    symbol: MetalSymbolPath,
    idempotency_key: UUID,
    portfolio: OwnedActivePortfolioDep,
    db: DbDep,
) -> MetalTradeReceipt:
    await _admit(db)
    try:
        receipt = await metal_trading.lookup_receipt(
            db, portfolio=portfolio, symbol=symbol, idempotency_key=idempotency_key
        )
    except TradeRefused as exc:
        raise _refusal(exc) from None
    if receipt is None:
        raise HTTPException(404, detail={"code": "receipt_not_found"})
    return receipt
