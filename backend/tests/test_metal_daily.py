from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from app.services.metal_daily import (
    MAX_BYTES,
    WARN_BYTES,
    DailySourceError,
    completed_rows,
    daily_reference,
    daily_rows,
    fetch_daily_csv,
)
from app.services.metal_qualification import WORLDSPOTRATE_DAILY_ENDPOINT

DAY = date(2026, 12, 9)
RECEIVED = datetime(2026, 12, 10, 0, 15, tzinfo=UTC)
SYMBOLS = ("XAU", "XAG", "XPT")
CLOSES = ("3832.465", "46.9825", "1390.015")
METALS = ("gold", "silver", "platinum", "palladium", "copper")
HEADER = "date," + ",".join(
    f"{metal}_{field}" for metal in METALS for field in ("open", "high", "low", "close")
)


def _row(day: date, closes: tuple[str, ...]) -> str:
    groups = (("28", "4500", "24", price) for price in (*closes, "1300", "4"))
    return day.isoformat() + "," + ",".join(value for group in groups for value in group)


def daily_body(day: date = DAY, closes: tuple[str, ...] = CLOSES) -> bytes:
    prior = _row(day - timedelta(days=1), ("3829", "45", "1389"))
    return f"{HEADER}\n{_row(day, closes)}\n{prior}\n".encode()


class FixtureStream(httpx.AsyncByteStream):
    def __init__(self, content: bytes) -> None:
        self.content = content

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for offset in range(0, len(self.content), 8192):
            yield self.content[offset : offset + 8192]


def stream_response(content: bytes, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        200, headers={"content-type": "text/csv", **(headers or {})}, stream=FixtureStream(content)
    )


def test_daily_reference_uses_qualified_exact_closes_with_original_utc_clock() -> None:
    final = completed_rows(daily_rows(daily_body(), runtime_bounds=True), RECEIVED)
    assert final is not None
    for symbol, expected in zip(SYMBOLS, CLOSES, strict=True):
        observation, policy = daily_reference(*final, symbol, RECEIVED, exact_ledger_scale=True)
        assert observation.reference == Decimal(expected)
        assert observation.price_date == DAY
        assert observation.observed_at == datetime(2026, 12, 9, tzinfo=UTC)
        assert observation.published_at == RECEIVED
        assert policy.next_publication_at == datetime(2026, 12, 11, tzinfo=UTC)
        assert policy.grace_seconds == 14_400
        assert policy.max_age_seconds == 187_200


@pytest.mark.parametrize(
    ("close", "reason"),
    [
        ("3829", "daily_carried_or_unverified"),
        ("11", "daily_carried_or_unverified"),
        ("NaN", "invalid_daily_prices"),
        ("not-a-price", "invalid_price"),
        ("3832.465000001", "unrepresentable_daily_close"),
    ],
)
def test_invalid_gold_does_not_discard_qualified_siblings(close: str, reason: str) -> None:
    final = completed_rows(
        daily_rows(daily_body(closes=(close, *CLOSES[1:])), runtime_bounds=True), RECEIVED
    )
    assert final is not None
    with pytest.raises(DailySourceError, match=reason):
        daily_reference(*final, "XAU", RECEIVED, exact_ledger_scale=True)
    for symbol, expected in zip(SYMBOLS[1:], CLOSES[1:], strict=True):
        observation, _ = daily_reference(*final, symbol, RECEIVED, exact_ledger_scale=True)
        assert observation.reference == Decimal(expected)


@pytest.mark.parametrize("delta", [-1, 1])
def test_requires_completed_previous_calendar_day(delta: int) -> None:
    assert (
        completed_rows(
            daily_rows(daily_body(day=DAY + timedelta(days=delta)), runtime_bounds=True),
            RECEIVED,
        )
        is None
    )


def test_three_years_of_wide_rows_fits_measured_runtime_cap() -> None:
    rows = daily_body() + b"".join(
        f"{DAY - timedelta(days=offset)},{','.join(['1.' + '0' * 62] * 20)}\n".encode()
        for offset in range(2, 1121)
    )
    assert len(rows) < WARN_BYTES
    assert len(daily_rows(rows, runtime_bounds=True)) == 1121


@pytest.mark.parametrize(
    "invalid",
    [
        daily_body() + daily_body().splitlines()[1] + b"\n",
        daily_body().replace(b"3832.465", b"4" * 65),
        daily_body().replace(b"3832.465", b'"3832.\n465"'),
        daily_body().replace(b"gold_open", b"x" * 513),
        daily_body().replace(b"3832.465", b"4" * 1400),
        daily_body().replace(b"gold_close", b"gold_open"),
    ],
)
def test_refuses_bad_runtime_shape(invalid: bytes) -> None:
    with pytest.raises(DailySourceError, match="invalid_daily_rows"):
        daily_rows(invalid, runtime_bounds=True)


@pytest.mark.parametrize("declared_length", [None, str(MAX_BYTES), str(MAX_BYTES + 1)])
async def test_rejects_first_extra_identity_byte_with_or_without_length(
    declared_length: str | None,
) -> None:
    def response(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == WORLDSPOTRATE_DAILY_ENDPOINT
        assert request.headers["accept-encoding"] == "identity"
        assert "cookie" not in request.headers
        assert "authorization" not in request.headers
        headers = {"content-length": declared_length} if declared_length is not None else {}
        return stream_response(b"y" * (MAX_BYTES + 1), headers)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(response), cookies={"test-cookie": "discard"}
    ) as client:
        with pytest.raises(DailySourceError, match="response_too_large") as exc:
            await fetch_daily_csv(client, budget_seconds=5)
        if declared_length != str(MAX_BYTES + 1):
            assert exc.value.byte_count == MAX_BYTES + 1


@pytest.mark.parametrize(
    ("status", "headers", "reason"),
    [
        (429, {}, "provider_rate_limited"),
        (302, {"location": "https://example.test/other"}, "unexpected_redirect"),
        (200, {"content-type": "text/plain"}, "unexpected_content_type"),
        (
            200,
            {"content-type": "text/csv", "content-encoding": "gzip"},
            "unexpected_content_encoding",
        ),
        (200, {"content-type": "text/csv", "content-length": "1"}, "invalid_content_length"),
    ],
)
async def test_refuses_unqualified_http_response(
    status: int, headers: dict[str, str], reason: str
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(status, headers=headers, stream=FixtureStream(daily_body()))
        ),
        follow_redirects=True,
    ) as client:
        with pytest.raises(DailySourceError, match=reason):
            await fetch_daily_csv(client, budget_seconds=5)


async def test_reads_one_valid_response() -> None:
    content = daily_body()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: stream_response(content, {"content-length": str(len(content))})
        )
    ) as client:
        assert await fetch_daily_csv(client, budget_seconds=5) == content
