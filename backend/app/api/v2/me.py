from fastapi import APIRouter, Response

from app.core.deps import CurrentUserDep, DbDep, SettingsDep
from app.schemas.auth import IdentityOut
from app.services import accounts
from app.services.access_list import stock_access_allowed

router = APIRouter(tags=["me"])


@router.get(
    "/me",
    response_model=IdentityOut,
    summary="Current session identity",
    description="Returns the signed-in user's email independently of portfolio ownership.",
)
async def get_me(user: CurrentUserDep, db: DbDep, response: Response) -> IdentityOut:
    response.headers["Cache-Control"] = "no-store"
    return await accounts.get_me(db, user.id)


@router.get("/stock-access", summary="Current session permission to use stocks")
async def get_stock_access(
    user: CurrentUserDep, settings: SettingsDep, response: Response
) -> dict[str, bool]:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie, Authorization"
    return {"allowed": await stock_access_allowed(settings, user.email)}
