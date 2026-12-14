"""Restricted enrollment of the fixed roster and its licensed daily source."""

import argparse
import asyncio
import json
import os
import stat
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine

from app.core.config import get_settings
from app.db.connection import database_connect_args
from app.models.metal import MetalSourceReview
from app.models.price import Coin
from app.services.metal_qualification import (
    WORLDSPOTRATE_DAILY_BASIS,
    WORLDSPOTRATE_DAILY_ENDPOINT,
    MetalObservation,
    QuoteIdentity,
    UsageReview,
    _verify_usage,
)

_METAL_SCHEMA_REVISIONS = ("0032", "0033", "0034")
METAL_ROSTER = {"XAU": "Gold", "XAG": "Silver", "XPT": "Platinum"}
METAL_SOURCE = "worldspotrate"
METAL_TERMS_URL = "https://worldspotrate.com/data/"
METAL_LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
METAL_ATTRIBUTION = (
    "WorldSpotRate (https://worldspotrate.com/data/), "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). "
    "USD daily close used as a simulation reference."
)
_ROSTER_INDEX = {symbol: order for order, symbol in enumerate(METAL_ROSTER)}
_LOCK_NAMESPACE = 1026033001
_MAX_INPUT_BYTES = 8192
_ReviewText = Annotated[str, Field(min_length=1, max_length=1024)]
_ScopeValues = Annotated[frozenset[_ReviewText], Field(min_length=1, max_length=16)]


class MetalReviewScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms_revision: _ReviewText
    purposes: _ScopeValues
    receipt_fields: _ScopeValues
    retention_conditions: _ReviewText
    retirement_terms: _ReviewText


class MetalReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(strict=True, gt=0, le=9_223_372_036_854_775_807)
    source: Literal["worldspotrate"]
    endpoint: Literal["https://worldspotrate.com/api/data/metals-daily.csv"]
    basis: Literal["utc_daily_composite_close"]
    terms_url: Literal["https://worldspotrate.com/data/"]
    license_url: Literal["https://creativecommons.org/licenses/by/4.0/"]
    reviewed_at: AwareDatetime
    valid_until: AwareDatetime
    withdrawn: bool = Field(strict=True)
    scopes: dict[str, MetalReviewScope] = Field(min_length=3, max_length=3)


async def lock_metal_symbol(db: AsyncConnection | AsyncSession, symbol: str) -> None:
    """Serialize quote or authority changes with a confirmation for this symbol."""
    await db.execute(
        text("SELECT pg_catalog.pg_advisory_xact_lock(:namespace,:symbol)"),
        {"namespace": _LOCK_NAMESPACE, "symbol": _ROSTER_INDEX[symbol]},
    )


async def _lock_roster(conn: AsyncConnection) -> None:
    for symbol in METAL_ROSTER:
        await lock_metal_symbol(conn, symbol)


async def _require_metal_migrator(conn: AsyncConnection) -> None:
    allowed = await conn.scalar(
        text(
            "SELECT session_user='birja_migrator' AND current_user=session_user "
            "AND (SELECT count(*)=1 AND bool_and(version_num=ANY(:revisions)) "
            "FROM public.alembic_version)"
        ),
        {"revisions": _METAL_SCHEMA_REVISIONS},
    )
    if not allowed:
        raise ValueError("Metal enrollment requires an authenticated metal-schema migrator")


async def enroll_metal_roster(conn: AsyncConnection) -> None:
    """Insert only absent exact identities. An inconsistent row aborts the transaction."""
    await _require_metal_migrator(conn)
    await _lock_roster(conn)
    expected = [
        {
            "symbol": symbol,
            "name": name,
            "asset_class": "metal",
            "kraken_pair": None,
            "sort_order": order,
            "is_active": True,
        }
        for order, (symbol, name) in enumerate(METAL_ROSTER.items())
    ]
    await conn.execute(
        pg_insert(Coin)
        .values(expected)
        .on_conflict_do_nothing(index_elements=[Coin.asset_class, Coin.symbol])
    )
    actual = (
        (
            await conn.execute(
                select(
                    Coin.symbol,
                    Coin.name,
                    Coin.asset_class,
                    Coin.kraken_pair,
                    Coin.sort_order,
                    Coin.is_active,
                )
                .where(Coin.asset_class == "metal")
                .order_by(Coin.sort_order)
            )
        )
        .mappings()
        .all()
    )
    if [dict(row) for row in actual] != expected:
        raise ValueError("Existing metal registry does not match the fixed roster")


def _review_values(review: MetalReviewInput) -> dict[str, object]:
    if review.scopes.keys() != METAL_ROSTER.keys():
        raise ValueError("Metal source review must cover the fixed roster")
    if (
        review.endpoint != WORLDSPOTRATE_DAILY_ENDPOINT
        or review.basis != WORLDSPOTRATE_DAILY_BASIS
        or review.reviewed_at.utcoffset() != UTC.utcoffset(None)
        or review.valid_until.utcoffset() != UTC.utcoffset(None)
    ):
        raise ValueError("Metal source review must name the exact UTC daily product")
    scopes: dict[str, object] = {}
    for symbol, scope in review.scopes.items():
        identity = QuoteIdentity(
            symbol,
            review.source,
            review.endpoint,
            "keyless",
            review.basis,
            "daily",
            "daily_reference",
        )
        _verify_usage(
            MetalObservation(
                identity, "USD", "toz", "currency_per_unit", review.reviewed_at, review.reviewed_at
            ),
            UsageReview(
                identity,
                review.terms_url,
                scope.terms_revision,
                review.reviewed_at,
                review.valid_until,
                scope.purposes,
                METAL_ATTRIBUTION,
                scope.receipt_fields,
                scope.retention_conditions,
                scope.retirement_terms,
            ),
            review.reviewed_at,
        )
        scopes[symbol] = {
            **scope.model_dump(),
            "purposes": sorted(scope.purposes),
            "receipt_fields": sorted(scope.receipt_fields),
        }
    return {
        "revision": review.revision,
        "source": review.source,
        "endpoint": review.endpoint,
        "basis": review.basis,
        "terms_url": review.terms_url,
        "license_url": review.license_url,
        "attribution": METAL_ATTRIBUTION,
        "reviewed_at": review.reviewed_at,
        "valid_until": review.valid_until,
        "withdrawn": review.withdrawn,
        "scopes": scopes,
    }


async def apply_metal_source_review(
    conn: AsyncConnection, review: MetalReviewInput, *, now: datetime | None = None
) -> None:
    await _require_metal_migrator(conn)
    await _lock_roster(conn)
    values = _review_values(review)
    digest = sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()
    current = (
        await conn.execute(
            select(MetalSourceReview.revision, MetalSourceReview.digest)
            .order_by(MetalSourceReview.revision.desc())
            .limit(1)
        )
    ).one_or_none()
    if current is not None:
        if (review.revision, digest) == tuple(current):
            return
        if review.revision <= current.revision:
            raise ValueError("Metal source review revision is stale or already used")
    if not review.reviewed_at <= (now or datetime.now(UTC)) < review.valid_until:
        raise ValueError("Metal source review is outside its approval interval")
    await conn.execute(insert(MetalSourceReview).values(**values, digest=digest))


def _read_review(path: Path) -> MetalReviewInput:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Metal source review must be a regular file")
        raw = stream.read(_MAX_INPUT_BYTES + 1)
    if len(raw) > _MAX_INPUT_BYTES:
        raise ValueError("Metal source review exceeds its input bound")
    return MetalReviewInput.model_validate_json(raw)


async def _activate(path: Path) -> None:
    from app.db.portfolio_migrate import require_migrator, require_source

    review = _read_review(path)
    settings = get_settings()
    url = make_url(settings.database_url)
    if (
        settings.env not in {"dev", "prod"}
        or url.host != "postgres"
        or url.port != 5432
        or url.username != "birja_migrator"
        or url.database != "birja"
        or not url.password
        or url.query
    ):
        raise ValueError("Explicit Compose metal review identity required")
    require_source()
    engine = create_async_engine(
        settings.database_url, connect_args=database_connect_args(settings, migration=True)
    )
    try:
        async with engine.begin() as conn:
            if await require_migrator(conn) not in _METAL_SCHEMA_REVISIONS:
                raise ValueError("Metal source review requires the exact successor schema")
            await apply_metal_source_review(conn, review)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply an explicitly reviewed metal source")
    parser.add_argument("review_file", type=Path)
    args = parser.parse_args()
    try:
        asyncio.run(_activate(args.review_file))
    except Exception:
        print("metal_source_review_applied=false diagnostics=redacted", file=sys.stderr)
        raise SystemExit(1) from None
    print("metal_source_review_applied=true")


if __name__ == "__main__":
    main()
