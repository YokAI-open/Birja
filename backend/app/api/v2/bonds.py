"""Signed-in bond discovery based on the currently published reviewed inputs."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.stock_trades import PrivateRoute
from app.core.deps import CurrentUserDep, DbDep
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.schemas.bonds import BondMarketListOut, BondMarketOut
from app.services import bond_markets


class _BondRoute(PrivateRoute):
    failure_context = "bond discovery request"
    failure_message = "Bond market data is unavailable. Try again shortly."


router = APIRouter(prefix="/bonds", tags=["bonds"], route_class=_BondRoute)
BondIssuePath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$", max_length=63)]


async def _admit(db: AsyncSession) -> None:
    try:
        await require_schema(await db.connection(), consumer="bond")
    except SchemaAdmissionError as exc:
        raise HTTPException(503, detail={"code": exc.reason}) from None


@router.get("", response_model=BondMarketListOut, summary="Search reviewed fixed-coupon issues")
async def list_bonds(
    user: CurrentUserDep, db: DbDep, q: Annotated[str, Query(max_length=80)] = ""
) -> BondMarketListOut:
    await _admit(db)
    states = await bond_markets.search_bond_market_states(db, q, as_of=bond_markets.bond_clock())
    return BondMarketListOut(items=[BondMarketOut.from_state(state) for state in states])


@router.get("/{issue_key}", response_model=BondMarketOut, summary="Read a reviewed bond issue")
async def get_bond(issue_key: BondIssuePath, user: CurrentUserDep, db: DbDep) -> BondMarketOut:
    await _admit(db)
    state = await bond_markets.load_bond_market_state(
        db, issue_key, as_of=bond_markets.bond_clock()
    )
    if state is None:
        raise HTTPException(404, detail={"code": "bond_not_found"})
    return BondMarketOut.from_state(state)
