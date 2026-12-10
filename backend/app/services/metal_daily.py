"""Read and validate the single reviewed WorldSpotRate daily CSV product."""

import asyncio
import csv
import io
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Final

import httpx

from app.services.metal_qualification import (
    WORLDSPOTRATE_DAILY_BASIS,
    WORLDSPOTRATE_DAILY_ENDPOINT,
    DailyPolicy,
    MetalObservation,
    QuoteIdentity,
)

REQUEST_SECONDS: Final = 5
MAX_BYTES: Final = 2 * 1024 * 1024
WARN_BYTES: Final = MAX_BYTES * 4 // 5
PUBLICATION_GRACE: Final = timedelta(hours=4)
QUOTE_AGE: Final = timedelta(hours=52)
_HEADER_BYTES = 512
_ROW_BYTES = 1360
_CELL_BYTES = 64
_STREAM_CHUNK = 8192
_FIELDS = ("open", "high", "low", "close")
_METALS = {"XAU": "gold", "XAG": "silver", "XPT": "platinum"}
_REQUIRED = {"date"} | {f"{metal}_{field}" for metal in _METALS.values() for field in _FIELDS}
_PRICE_SCALE = Decimal("0.00000001")
_PRICE_LIMIT = Decimal(10**12)


class DailySourceError(ValueError):
    """Keep only a fixed reason and a bounded observed byte count."""

    def __init__(self, reason: str, *, byte_count: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.byte_count = byte_count


def new_daily_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(REQUEST_SECONDS),
    )


async def fetch_daily_csv(http: httpx.AsyncClient, *, budget_seconds: float) -> bytes:
    """Read identity bytes with a separate cap from the Phase 32 evidence collector."""
    if not 0 < budget_seconds <= REQUEST_SECONDS:
        raise DailySourceError("request_deadline_passed")
    body = bytearray()
    http.cookies.clear()
    try:
        async with (
            asyncio.timeout(budget_seconds),
            http.stream(
                "GET",
                WORLDSPOTRATE_DAILY_ENDPOINT,
                headers={"accept": "text/csv", "accept-encoding": "identity"},
                follow_redirects=False,
            ) as response,
        ):
            status = response.status_code
            if status == 429:
                raise DailySourceError("provider_rate_limited")
            if 300 <= status < 400:
                raise DailySourceError("unexpected_redirect")
            if status != 200:
                raise DailySourceError("unexpected_http_status")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise DailySourceError("unexpected_content_encoding")
            if (
                response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                != "text/csv"
            ):
                raise DailySourceError("unexpected_content_type")
            content_length = response.headers.get("content-length")
            declared = None
            if content_length is not None:
                if (
                    not content_length.isascii()
                    or not content_length.isdecimal()
                    or len(content_length) > 10
                ):
                    raise DailySourceError("invalid_content_length")
                declared = int(content_length)
                if declared > MAX_BYTES:
                    raise DailySourceError("response_too_large")
            async for chunk in response.aiter_raw(chunk_size=_STREAM_CHUNK):
                if len(body) + len(chunk) > MAX_BYTES:
                    raise DailySourceError("response_too_large", byte_count=MAX_BYTES + 1)
                body.extend(chunk)
            if declared is not None and declared != len(body):
                raise DailySourceError("invalid_content_length", byte_count=len(body))
    except TimeoutError, httpx.TimeoutException:
        raise DailySourceError("request_timeout", byte_count=len(body)) from None
    except httpx.TransportError:
        raise DailySourceError("request_transport_error", byte_count=len(body)) from None
    finally:
        http.cookies.clear()
    return bytes(body)


def daily_rows(content: bytes, *, runtime_bounds: bool) -> dict[date, dict[str, str]]:
    """Decode calendar identities once while retaining per-metal string values."""
    days: dict[date, dict[str, str]] = {}
    if runtime_bounds:
        if len(content) > MAX_BYTES:
            raise DailySourceError("response_too_large", byte_count=MAX_BYTES + 1)
        header, _, rows = content.partition(b"\n")
        if len(header) > _HEADER_BYTES or any(
            len(line) + 1 > _ROW_BYTES for line in rows.split(b"\n")
        ):
            raise DailySourceError("invalid_daily_rows")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header_fields = reader.fieldnames or []
        names = set(header_fields)
        if not names.issuperset(_REQUIRED) or len(header_fields) != len(names):
            raise ValueError
        if runtime_bounds and (
            len(header_fields) > 21
            or any(
                not name.isascii() or not name.replace("_", "").isalnum() for name in header_fields
            )
        ):
            raise ValueError
        for row in reader:
            if None in row or not all(isinstance(value, str) for value in row.values()):
                raise ValueError
            if runtime_bounds and any(
                "\r" in value or "\n" in value or len(value.encode("utf-8")) > _CELL_BYTES
                for value in row.values()
            ):
                raise ValueError
            day = date.fromisoformat(row["date"])
            if row["date"] != day.isoformat() or day in days:
                raise ValueError
            days[day] = row
    except ValueError, csv.Error:
        raise DailySourceError("invalid_daily_rows") from None
    return days


def completed_rows(
    rows: dict[date, dict[str, str]], received: datetime
) -> tuple[date, dict[str, str], dict[str, str]] | None:
    day = received.date() - timedelta(days=1)
    latest = rows.get(day)
    prior = rows.get(day - timedelta(days=1))
    if latest is None or prior is None or max(rows) != day:
        return None
    return day, latest, prior


def _price(value: str) -> Decimal:
    if len(value) > _CELL_BYTES:
        raise DailySourceError("invalid_price")
    try:
        return Decimal(value)
    except InvalidOperation:
        raise DailySourceError("invalid_price") from None


def daily_reference(
    day: date,
    row: dict[str, str],
    prior: dict[str, str],
    symbol: str,
    received: datetime,
    *,
    exact_ledger_scale: bool,
) -> tuple[MetalObservation, DailyPolicy]:
    """Select one non-carried close and preserve its original daily clock."""
    metal = _METALS[symbol]
    opening, high, low, close = (_price(row[f"{metal}_{field}"]) for field in _FIELDS)
    prior_close = _price(prior[f"{metal}_close"])
    if not all(
        value.is_finite() and value > 0 for value in (opening, high, low, close, prior_close)
    ):
        raise DailySourceError("invalid_daily_prices")
    if low >= high or not (low <= opening <= high and low <= close <= high) or close == prior_close:
        raise DailySourceError("daily_carried_or_unverified")
    if exact_ledger_scale and (close >= _PRICE_LIMIT or close != close.quantize(_PRICE_SCALE)):
        raise DailySourceError("unrepresentable_daily_close")
    identity = QuoteIdentity(
        symbol,
        "worldspotrate",
        WORLDSPOTRATE_DAILY_ENDPOINT,
        "keyless",
        WORLDSPOTRATE_DAILY_BASIS,
        "daily",
        "daily_reference",
    )
    observation = MetalObservation(
        identity,
        "USD",
        "toz",
        "currency_per_unit",
        datetime.combine(day, time.min, tzinfo=UTC),
        received,
        reference=close,
        clock_basis="daily_publication",
        price_date=day,
        # A present completed row gives the latest possible publication time,
        # since the provider specifies no exact minute.
        published_at=received,
        observation_precision="date",
        final=True,
    )
    policy = DailyPolicy(
        identity,
        day,
        "UTC",
        "https://worldspotrate.com/data/",
        datetime.combine(day + timedelta(days=2), time.min, tzinfo=UTC),
        int(PUBLICATION_GRACE.total_seconds()),
        int(QUOTE_AGE.total_seconds()),
        observation_precision="date",
    )
    return observation, policy
