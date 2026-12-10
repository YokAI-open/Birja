"""Signed-in metals discovery from the already admitted daily observations."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.stock_trades import PrivateRoute
from app.core.deps import CurrentUserDep, DbDep
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.schemas.metals import MetalMarketListOut, MetalMarketOut
from app.services import metal_markets


class _MetalRoute(PrivateRoute):
    failure_context = "metal discovery request"
    failure_message = "Metal market data is unavailable. Try again shortly."


router = APIRouter(prefix="/metals", tags=["metals"], route_class=_MetalRoute)
MetalSymbolPath = Annotated[str, Path(pattern=r"^[A-Z]{3}$", max_length=3)]


async def _admit(db: AsyncSession) -> None:
    try:
        await require_schema(await db.connection(), consumer="metal")
    except SchemaAdmissionError as exc:
        raise HTTPException(503, detail={"code": exc.reason}) from None


@router.get("", response_model=MetalMarketListOut, summary="Read the three metal markets")
async def list_metals(user: CurrentUserDep, db: DbDep) -> MetalMarketListOut:
    await _admit(db)
    states = await metal_markets.list_metal_markets(db, as_of=metal_markets.metal_clock())
    return MetalMarketListOut(items=[MetalMarketOut.from_state(state) for state in states])


@router.get("/{symbol}", response_model=MetalMarketOut, summary="Read one reviewed metal")
async def get_metal(symbol: MetalSymbolPath, user: CurrentUserDep, db: DbDep) -> MetalMarketOut:
    await _admit(db)
    state = await metal_markets.load_metal_market(db, symbol, as_of=metal_markets.metal_clock())
    if state is None:
        raise HTTPException(404, detail={"code": "metal_not_found"})
    return MetalMarketOut.from_state(state)
