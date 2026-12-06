import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import TYPE_CHECKING

import httpx
import pytest
import pytest_asyncio
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from tests.guard import ensure_test_stack

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://birja_test:test@127.0.0.1:55432/birja_test"
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://:test@127.0.0.1:56379/0")

# Guard runs before any app import or fixture can touch a database.
ensure_test_stack(TEST_DATABASE_URL, TEST_REDIS_URL)

os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["REDIS_URL"] = TEST_REDIS_URL
os.environ["OTP_HMAC_SECRET"] = "test-only-otp-hmac-secret-0123456789-abcdefghij"
os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789-klmnopqrstuvwx"

if TYPE_CHECKING:
    from fastapi import FastAPI

    from app.core.config import Settings
    from tests.helpers import OutboxSender


@pytest.fixture(scope="session")
def settings() -> Settings:
    from app.core.config import Settings

    return Settings()


@pytest_asyncio.fixture(scope="session")
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(settings.database_url)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(scope="session")
async def redis_client(settings: Settings) -> AsyncIterator[Redis]:
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture(scope="session")
def app(settings: Settings) -> FastAPI:
    from app.main import create_app

    return create_app(settings)


@pytest.fixture(scope="session")
def dividend_owner_prerequisite() -> None:
    """Explicit disposable-test bootstrap; application migrations never create roles."""
    import asyncio

    from tests.test_migrations import ensure_dividend_test_owner

    asyncio.run(ensure_dividend_test_owner())


@pytest.fixture(scope="session", autouse=True)
def provision_test_migration_owner(dividend_owner_prerequisite: None) -> None:
    """Finite revision-aware owner validation precedes EVERY test session.

    This supports migration-only0021/22 setup, not partial runtime admission;
    only the separately qualified current bootstrap can grant runtime authority.
    """


@pytest.fixture(scope="session")
def migrated() -> None:
    import asyncio

    from tests.test_migrations import install_current_test_grants, run_test_migration

    run_test_migration("head")
    asyncio.run(install_current_test_grants())


@pytest_asyncio.fixture(scope="session")
async def running_app(app: FastAPI, migrated: None) -> AsyncIterator[FastAPI]:
    async with app.router.lifespan_context(app):
        yield app


@pytest_asyncio.fixture(scope="session")
async def client(running_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=running_app), base_url="http://test"
    ) as c:
        yield c


@pytest_asyncio.fixture
async def auth_client(running_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # https so the Secure CSRF cookie is kept; fresh cookie jar per test.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=running_app), base_url="https://test"
    ) as c:
        yield c


@pytest.fixture
def outbox(running_app: FastAPI) -> Iterator[OutboxSender]:
    from tests.helpers import OutboxSender

    original = running_app.state.email_sender
    sender = OutboxSender()
    running_app.state.email_sender = sender
    yield sender
    running_app.state.email_sender = original


@pytest_asyncio.fixture
async def db(engine: AsyncEngine, migrated: None) -> AsyncIterator[AsyncSession]:
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session


@pytest_asyncio.fixture
async def new_user(engine: AsyncEngine, migrated: None) -> Callable[[], Awaitable[int]]:
    async def _make() -> int:
        from app.services.accounts import get_or_create_user
        from tests.helpers import unique_email

        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            user_id, _ = await get_or_create_user(session, unique_email("trader"))
            await session.commit()
        return user_id

    return _make


@pytest_asyncio.fixture
async def clean_prices(engine: AsyncEngine, migrated: None) -> AsyncIterator[None]:
    from sqlalchemy import delete

    from app.models.price import Price

    async def _wipe() -> None:
        async with engine.begin() as conn:
            await conn.execute(delete(Price))

    await _wipe()
    yield
    await _wipe()


@pytest_asyncio.fixture(autouse=True)
async def clean_auth_redis(redis_client: Redis) -> None:
    for pattern in ("sim:otp:*", "sim:rl:*", "sim:lock:*"):
        async for key in redis_client.scan_iter(match=pattern):
            await redis_client.delete(key)


@pytest_asyncio.fixture
async def clean_account_attempts(redis_client: Redis) -> AsyncIterator[None]:
    """Keep the shared synthetic provider quota local to each test."""
    from app.tasks.stock_scheduler import ACCOUNT_WINDOW_PREFIX

    async def clear() -> None:
        async for key in redis_client.scan_iter(match=ACCOUNT_WINDOW_PREFIX + "*"):
            await redis_client.delete(key)

    await clear()
    yield
    await clear()


@pytest_asyncio.fixture
async def clean_stock_discovery(engine: AsyncEngine, migrated: None) -> AsyncIterator[None]:
    """Clear synthetic mutable discovery state, preserving both seeded catalogues."""
    from sqlalchemy import delete

    from app.models.stock import StockDataAdmission, StockQuote, StockSession

    async def _wipe() -> None:
        async with engine.begin() as conn:
            for model in (StockQuote, StockSession, StockDataAdmission):
                await conn.execute(delete(model))

    await _wipe()
    yield
    await _wipe()
