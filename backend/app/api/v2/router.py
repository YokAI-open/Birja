from fastapi import APIRouter

from app.api.v2.auth import router as auth_router
from app.api.v2.bond_trades import router as bond_trades_router
from app.api.v2.bonds import router as bonds_router
from app.api.v2.history import router as history_router
from app.api.v2.market_history import router as market_history_router
from app.api.v2.me import router as me_router
from app.api.v2.metal_trades import router as metal_trades_router
from app.api.v2.metals import router as metals_router
from app.api.v2.portfolios import router as portfolios_router
from app.api.v2.stock_catalog import router as stock_catalog_router
from app.api.v2.stock_trades import router as stock_trades_router
from app.api.v2.trades import router as trades_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(bonds_router)
api_router.include_router(bond_trades_router)
api_router.include_router(me_router)
api_router.include_router(metals_router)
api_router.include_router(metal_trades_router)
api_router.include_router(portfolios_router)
api_router.include_router(history_router)
api_router.include_router(market_history_router)
api_router.include_router(trades_router)
api_router.include_router(stock_trades_router)
api_router.include_router(stock_catalog_router)
