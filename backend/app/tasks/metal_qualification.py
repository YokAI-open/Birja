"""Collect bounded public metal observations or replay an archived qualification packet."""

from __future__ import annotations

import argparse
import asyncio
import csv
import fcntl
import io
import json
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import to_jsonable_python

from app.services.accounts import STARTING_CASH
from app.services.metal_qualification import (
    METAL_SYMBOLS,
    WORLDSPOTRATE_DAILY_BASIS,
    WORLDSPOTRATE_DAILY_ENDPOINT,
    DailyPolicy,
    IntradayPolicy,
    MetalObservation,
    MetalRefused,
    QuoteIdentity,
    UsageReview,
    normalize_quote,
    qualify_observation,
)

REQUEST_TIMEOUT = 5
MAX_ATTEMPTS = 24
_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_INPUT_BYTES = 1024 * 1024
MetalSymbol = Literal["XAU", "XAG", "XPT"]
_SYMBOLS: tuple[MetalSymbol, ...] = ("XAU", "XAG", "XPT")
_STANDARD = "https://standardbullion.com"
_STANDARD_CLOCK = f"{_STANDARD}/gold-price-api"
_GOLDPRICE_CLOCK = "https://goldprice.dev/methodology"
_WORLDSPOTRATE_SCOPE = "https://worldspotrate.com/data/"
_DAILY_GRACE_SECONDS = 4 * 60 * 60
_DAILY_MAX_AGE_SECONDS = 52 * 60 * 60
_DAILY_METALS = {"XAU": "gold", "XAG": "silver", "XPT": "platinum"}
_DECIMAL_FIELDS = frozenset({"bid", "ask", "reference"})

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Reference = Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=1024)]
RouteId = Literal[
    "standard_raw",
    "standard_bundle",
    "goldprice_spot",
    "standard_xau",
    "standard_xag",
    "standard_xpt",
    "worldspotrate_daily",
]


@dataclass(frozen=True)
class Route:
    url: str
    symbols: tuple[str, ...] = _SYMBOLS
    media_type: str = "application/json"


ROUTES: dict[RouteId, Route] = {
    "standard_raw": Route(f"{_STANDARD}/api/v1/spot-prices"),
    "standard_bundle": Route(f"{_STANDARD}/spot-prices.json"),
    "goldprice_spot": Route("https://api.goldprice.dev/v1/prices?include=sources"),
    "standard_xau": Route(f"{_STANDARD}/api/v1/market/history?metal=XAU&range=3m", ("XAU",)),
    "standard_xag": Route(f"{_STANDARD}/api/v1/market/history?metal=XAG&range=3m", ("XAG",)),
    "standard_xpt": Route(f"{_STANDARD}/api/v1/market/history?metal=XPT&range=3m", ("XPT",)),
    "worldspotrate_daily": Route(WORLDSPOTRATE_DAILY_ENDPOINT, media_type="text/csv"),
}


class EvidenceError(ValueError):
    """Stable reason for refusing a local input, campaign or source response."""


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CollectionGrant(EvidenceModel):
    route: RouteId
    scope_reference: Reference
    revision: Annotated[str, Field(min_length=1, max_length=256)]
    reviewed_at: AwareDatetime
    valid_until: AwareDatetime
    purposes: frozenset[str]
    rounds: tuple[Name, ...] = ()
    receipt_reviews: Annotated[tuple[UsageReview, ...], Field(max_length=3)] = ()


class CollectionReview(EvidenceModel):
    schema_version: Literal[1]
    campaign: Name
    rounds: Annotated[tuple[Name, ...], Field(min_length=1, max_length=24)]
    grants: Annotated[tuple[CollectionGrant, ...], Field(min_length=1, max_length=len(ROUTES))]


class ReceiptLink(EvidenceModel):
    uri: Reference
    sha256: Digest
    checked_at: AwareDatetime


class Candidate(EvidenceModel):
    observation: MetalObservation
    review: UsageReview
    policy: IntradayPolicy | DailyPolicy
    receipt_sha256: Digest


class Refusal(EvidenceModel):
    refusal: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,95}$")]


class MetalPacket(EvidenceModel):
    symbol: MetalSymbol
    intraday: Candidate | Refusal
    daily: Candidate | Refusal


class ReplayInput(EvidenceModel):
    schema_version: Literal[1]
    as_of: AwareDatetime
    source_receipts: Annotated[tuple[ReceiptLink, ...], Field(max_length=24)]
    metals: Annotated[tuple[MetalPacket, ...], Field(min_length=3, max_length=3)]


def _json_text(value: object) -> str:
    return json.dumps(to_jsonable_python(value), sort_keys=True, ensure_ascii=True) + "\n"


def _decode(content: bytes, *, local: bool = False) -> dict[str, object]:
    reason = "invalid_input" if local else "invalid_response"

    def object_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result or (
                local
                and key in _DECIMAL_FIELDS
                and value is not None
                and not isinstance(value, str)
            ):
                raise EvidenceError(reason)
            result[key] = value
        return result

    def nonfinite(_: str) -> object:
        raise EvidenceError(reason)

    try:
        value = json.loads(
            content, object_pairs_hook=object_pairs, parse_float=Decimal, parse_constant=nonfinite
        )
    except (ValueError, RecursionError, InvalidOperation) as exc:
        raise EvidenceError(reason) from exc
    if not isinstance(value, dict):
        raise EvidenceError(reason)
    return value


def _read(path: Path) -> bytes:
    with path.open("rb") as stream:
        content = stream.read(_MAX_INPUT_BYTES + 1)
    if len(content) > _MAX_INPUT_BYTES:
        raise EvidenceError("input_too_large")
    _decode(content, local=True)
    return content


def _utc(value: datetime) -> bool:
    return value.utcoffset() == timedelta(0)


def _reference_valid(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return bool(parsed.hostname) and parsed.username is None
    except ValueError:
        return False


def _candidate_result(
    candidate: Candidate | Refusal,
    symbol: str,
    mode: str,
    links: set[tuple[str, str, datetime]],
    as_of: datetime,
) -> dict[str, object]:
    if isinstance(candidate, Refusal):
        return {"refusal": candidate.refusal}
    observation = candidate.observation
    identity = observation.identity
    if (identity.symbol, identity.mode) != (symbol, mode):
        return {"refusal": "candidate_identity_mismatch"}
    if (identity.endpoint, candidate.receipt_sha256, observation.retrieved_at) not in links:
        return {"refusal": "missing_source_receipt"}
    try:
        qualified = qualify_observation(
            observation,
            candidate.review,
            candidate.policy,
            as_of=as_of,
            starting_cash=STARTING_CASH,
        )
    except MetalRefused as exc:
        return {"refusal": exc.reason}
    return {
        "provider": identity.provider,
        "basis": identity.basis,
        "observed_at": observation.observed_at.isoformat(),
        "price_date": observation.price_date,
        "clock_basis": qualified.clock_basis,
        "bid_usd_per_toz": str(qualified.quote.bid),
        "ask_usd_per_toz": str(qualified.quote.ask),
        "quantity_toz": str(qualified.minimum.quantity),
        "buy_cash": str(qualified.minimum.buy_cash),
        "sell_cash": str(qualified.minimum.sell_cash),
    }


def replay(path: Path, as_of: datetime) -> tuple[bool, dict[str, object]]:
    """Replay explicit immutable observations, using no clock or external client."""
    content = _read(path)
    try:
        packet = ReplayInput.model_validate_json(content)
    except ValidationError as exc:
        raise EvidenceError("invalid_input") from exc
    if not _utc(packet.as_of) or not _utc(as_of) or packet.as_of != as_of:
        raise EvidenceError("as_of_mismatch")
    metals = {item.symbol: item for item in packet.metals}
    if set(metals) != METAL_SYMBOLS:
        raise EvidenceError("all_metals_required")
    if any(not _utc(link.checked_at) or link.checked_at > as_of for link in packet.source_receipts):
        raise EvidenceError("invalid_source_receipt")
    links = {(link.uri, link.sha256, link.checked_at) for link in packet.source_receipts}
    if len(links) != len(packet.source_receipts):
        raise EvidenceError("duplicate_source_receipt")
    decisions: list[dict[str, object]] = []
    for symbol in _SYMBOLS:
        item = metals[symbol]
        intraday = _candidate_result(item.intraday, symbol, "intraday", links, as_of)
        daily = _candidate_result(item.daily, symbol, "daily", links, as_of)
        selected = next(
            (
                name
                for name, lane in (("intraday", intraday), ("daily", daily))
                if "refusal" not in lane
            ),
            None,
        )
        decisions.append(
            {"symbol": symbol, "intraday": intraday, "daily": daily, "selected": selected}
        )
    complete = all(decision["selected"] is not None for decision in decisions)
    return complete, {
        "schema_version": 1,
        "complete": complete,
        "as_of": as_of.isoformat(),
        "input_sha256": sha256(content).hexdigest(),
        "metals": decisions,
    }


def _collection_allowed(grant: CollectionGrant, now: datetime) -> bool:
    return (
        "collection" in grant.purposes
        and _utc(grant.reviewed_at)
        and _utc(grant.valid_until)
        and grant.reviewed_at <= now < grant.valid_until
        and _reference_valid(grant.scope_reference)
    )


def _review_scope(review: CollectionReview, name: str, now: datetime) -> list[CollectionGrant]:
    rounds = set(review.rounds)
    if name not in rounds or len(rounds) != len(review.rounds):
        raise EvidenceError("collection_round_unreviewed")
    if len({grant.route for grant in review.grants}) != len(review.grants):
        raise EvidenceError("duplicate_collection_route")
    if any(set(grant.rounds) - rounds for grant in review.grants):
        raise EvidenceError("collection_round_unreviewed")
    grants = [grant for grant in review.grants if not grant.rounds or name in grant.rounds]
    if not grants or not all(_collection_allowed(grant, now) for grant in grants):
        raise EvidenceError("collection_use_unreviewed")
    return grants


def _write_once(path: Path, value: object, directory_fd: int) -> None:
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8"
    ) as file:
        file.write(_json_text(value))
        file.flush()
        os.fsync(file.fileno())
    os.fsync(directory_fd)


@contextmanager
def _reserve(
    output: Path, campaign: str, review_digest: str, round_name: str, attempts: int
) -> Iterator[tuple[int, int]]:
    output.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
            raise EvidenceError("private_output_required")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise EvidenceError("campaign_active") from exc
        identity_path = output / "campaign.json"
        identity = {"campaign": campaign, "review_sha256": review_digest}
        if not identity_path.exists():
            _write_once(identity_path, identity, fd)
        elif _decode(_read(identity_path), local=True) != identity:
            raise EvidenceError("campaign_review_mismatch")
        marker = output / f"{round_name}.reserved.json"
        if marker.exists():
            raise EvidenceError("round_already_reserved")
        used = 0
        for reservation in output.glob("*.reserved.json"):
            recorded = _decode(_read(reservation), local=True).get("attempts")
            if type(recorded) is not int or not 1 <= recorded <= len(ROUTES):
                raise EvidenceError("invalid_campaign_reservation")
            used += recorded
        if used + attempts > MAX_ATTEMPTS:
            raise EvidenceError("campaign_budget_exhausted")
        _write_once(marker, {"attempts": attempts}, fd)
        yield fd, used + attempts
    finally:
        os.close(fd)


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or "T" not in value:
        raise EvidenceError("invalid_source_clock")
    try:
        clock = datetime.fromisoformat(value)
    except ValueError as exc:
        raise EvidenceError("invalid_source_clock") from exc
    if not _utc(clock):
        raise EvidenceError("invalid_source_clock")
    return clock


def _price(value: object) -> Decimal:
    if type(value) not in (str, int, Decimal) or len(str(value)) > 64:
        raise EvidenceError("invalid_price")
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise EvidenceError("invalid_price") from exc


def _objects(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise EvidenceError("invalid_response")
    return value


def _parse_observation(
    payload: dict[str, object], route: RouteId, symbol: str, received: datetime
) -> MetalObservation:
    route_url = ROUTES[route].url
    if route == "standard_raw":
        rows = payload.get("prices")
        row = rows.get(symbol) if isinstance(rows, dict) else None
        if not isinstance(row, dict) or row.get("symbol") != symbol:
            raise EvidenceError("missing_metal")
        provider = row.get("provider")
        if (
            not isinstance(provider, str)
            or not provider.isascii()
            or not provider.isalnum()
            or len(provider) > 32
        ):
            raise EvidenceError("missing_upstream_reference")
        return MetalObservation(
            QuoteIdentity(
                symbol,
                "standard_bullion",
                route_url,
                "keyless",
                f"wholesale_dealer_bid_ask/{provider.lower()}",
                "intraday",
                "indicative_spot",
            ),
            "USD",
            "toz",
            "currency_per_unit",
            _timestamp(row.get("updatedAt")),
            received,
            bid=_price(row.get("bid")),
            ask=_price(row.get("ask")),
        )
    if route == "goldprice_spot":
        rows = [
            row
            for row in _objects(payload.get("symbols"))
            if row.get("symbol") == symbol and row.get("quote_currency") == "USD"
        ]
        if len(rows) != 1 or rows[0].get("unit") != "troy_ounce":
            raise EvidenceError("missing_metal")
        row = rows[0]
        sources = _objects(row.get("sources"))
        stale = row.get("is_stale")
        if not sources or not isinstance(stale, bool):
            raise EvidenceError("invalid_source_clock")
        basis = "futures_adjusted_spot" if symbol == "XPT" else "corrected_venue_composite"
        return MetalObservation(
            QuoteIdentity(
                symbol, "goldprice_dev", route_url, "keyless", basis, "intraday", "indicative_spot"
            ),
            "USD",
            "toz",
            "currency_per_unit",
            min(_timestamp(source.get("source_timestamp")) for source in sources),
            received,
            reference=_price(row.get("price")),
            computed_at=_timestamp(row.get("computed_at")),
            stale=stale,
            clock_basis="conservative",
        )
    raise EvidenceError(
        "bundle_clock_unverified" if route == "standard_bundle" else "daily_publication_unverified"
    )


def _source_metals(
    payload: dict[str, object], grant: CollectionGrant, received: datetime
) -> dict[str, object]:
    reviews = {review.identity: review for review in grant.receipt_reviews}
    results: dict[str, object] = {}
    for symbol in ROUTES[grant.route].symbols:
        facts: dict[str, object] = {}
        try:
            observation = _parse_observation(payload, grant.route, symbol, received)
            age = received - observation.observed_at
            facts["age_ms"] = age // timedelta(milliseconds=1)
            if grant.route == "standard_raw":
                facts["upstream_reference"] = observation.identity.basis.split("/", 1)[1]
            normalize_quote(observation)
            review = reviews.get(observation.identity)
            if review is None:
                raise EvidenceError("receipt_retention_unreviewed")
            policy = IntradayPolicy(
                observation.identity,
                _STANDARD_CLOCK if grant.route == "standard_raw" else _GOLDPRICE_CLOCK,
                clock_basis=observation.clock_basis,
            )
            qualify_observation(
                observation, review, policy, as_of=received, starting_cash=STARTING_CASH
            )
        except (EvidenceError, MetalRefused) as exc:
            facts["refusal"] = str(exc)
        else:
            facts["observation"] = observation
        results[symbol] = facts
    return results


def _daily_csv(content: bytes) -> dict[date, dict[str, str]]:
    required = {"date"} | {
        f"{metal}_{metric}"
        for metal in _DAILY_METALS.values()
        for metric in ("open", "high", "low", "close")
    }
    days: dict[date, dict[str, str]] = {}
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        header = reader.fieldnames or []
        if not required <= set(header) or len(header) != len(set(header)):
            raise EvidenceError("invalid_daily_rows")
        for row in reader:
            if None in row or not all(isinstance(value, str) for value in row.values()):
                raise EvidenceError("invalid_daily_rows")
            day = date.fromisoformat(row["date"])
            if row["date"] != day.isoformat() or day in days:
                raise EvidenceError("invalid_daily_rows")
            days[day] = row
    except (ValueError, csv.Error) as exc:
        raise EvidenceError("invalid_daily_rows") from exc
    return days


def _daily_metals(content: bytes, grant: CollectionGrant, received: datetime) -> dict[str, object]:
    rows = _daily_csv(content)
    previous_day = received.date() - timedelta(days=1)
    row = rows.get(previous_day)
    prior = rows.get(previous_day - timedelta(days=1))
    if row is None or prior is None or max(rows) != previous_day:
        return dict.fromkeys(_SYMBOLS, {"refusal": "daily_date_unavailable"})
    reviews = {review.identity: review for review in grant.receipt_reviews}
    results: dict[str, object] = {}
    for symbol in _SYMBOLS:
        metal = _DAILY_METALS[symbol]
        try:
            opening, high, low, close = (
                _price(row[f"{metal}_{metric}"]) for metric in ("open", "high", "low", "close")
            )
            prior_close = _price(prior[f"{metal}_close"])
            if not all(
                value.is_finite() and value > 0
                for value in (opening, high, low, close, prior_close)
            ):
                raise EvidenceError("invalid_daily_prices")
            if (
                low >= high
                or not (low <= opening <= high and low <= close <= high)
                or close == prior_close
            ):
                raise EvidenceError("daily_carried_or_unverified")
            identity = QuoteIdentity(
                symbol,
                "worldspotrate",
                WORLDSPOTRATE_DAILY_ENDPOINT,
                "keyless",
                WORLDSPOTRATE_DAILY_BASIS,
                "daily",
                "daily_reference",
            )
            review = reviews.get(identity)
            if review is None:
                raise EvidenceError("receipt_retention_unreviewed")
            observation = MetalObservation(
                identity,
                "USD",
                "toz",
                "currency_per_unit",
                datetime.combine(previous_day, time.min, tzinfo=UTC),
                received,
                reference=close,
                clock_basis="daily_publication",
                price_date=previous_day,
                # The date has closed and is present in the file by this clock.
                # The source supplies a publication schedule but no exact instant.
                published_at=received,
                observation_precision="date",
                final=True,
            )
            policy = DailyPolicy(
                identity,
                previous_day,
                "UTC",
                _WORLDSPOTRATE_SCOPE,
                datetime.combine(received.date() + timedelta(days=1), time.min, tzinfo=UTC),
                _DAILY_GRACE_SECONDS,
                _DAILY_MAX_AGE_SECONDS,
                observation_precision="date",
            )
            qualify_observation(
                observation, review, policy, as_of=received, starting_cash=STARTING_CASH
            )
        except (EvidenceError, MetalRefused) as exc:
            results[symbol] = {"refusal": str(exc)}
        else:
            results[symbol] = {"observation": observation, "policy": policy}
    return results


async def _attempt(client: httpx.AsyncClient, grant: CollectionGrant) -> dict[str, object]:
    route = ROUTES[grant.route]
    uri = route.url
    result: dict[str, object] = {"uri": uri, "route": grant.route}
    client.cookies.clear()
    try:
        async with (
            asyncio.timeout(REQUEST_TIMEOUT),
            client.stream("GET", uri, headers={"accept": route.media_type}) as response,
        ):
            status = response.status_code
            result["http_status"] = status
            if status == 429:
                raise EvidenceError("provider_rate_limited")
            if 300 <= status < 400:
                raise EvidenceError("unexpected_redirect")
            if status != 200:
                raise EvidenceError("unexpected_http_status")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise EvidenceError("unexpected_content_encoding")
            if (
                response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                != route.media_type
            ):
                raise EvidenceError("unexpected_content_type")
            length = response.headers.get("content-length")
            if length is not None:
                if not length.isascii() or not length.isdecimal() or len(length) > 10:
                    raise EvidenceError("invalid_content_length")
                if int(length) > _MAX_RESPONSE_BYTES:
                    raise EvidenceError("response_too_large")
            body = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=8192):
                if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                    raise EvidenceError("response_too_large")
                body.extend(chunk)
        received = datetime.now(UTC)
        result.update(
            checked_at=received.isoformat(), bytes=len(body), sha256=sha256(body).hexdigest()
        )
        if grant.route == "worldspotrate_daily":
            result["metals"] = _daily_metals(bytes(body), grant, received)
        else:
            payload = _decode(bytes(body))
            result["metals"] = _source_metals(payload, grant, received)
            if grant.route.startswith("standard_x"):
                points = _objects(payload.get("points"))
                result["point_count"] = len(points)
                result["daily_grain"] = payload.get("grain") == "daily"
        result["result"] = "received"
    except EvidenceError as exc:
        result["result"] = str(exc)
    except TimeoutError, httpx.TimeoutException:
        result["result"] = "request_timeout"
    except httpx.TransportError:
        result["result"] = "request_transport_error"
    result.setdefault("checked_at", datetime.now(UTC).isoformat())
    return result


async def collect(review_path: Path, output_dir: Path, name: str) -> dict[str, Any]:
    """Make one explicitly reviewed round from a single private campaign directory."""
    content = _read(review_path)
    try:
        review = CollectionReview.model_validate_json(content)
    except ValidationError as exc:
        raise EvidenceError("invalid_input") from exc
    grants = _review_scope(review, name, datetime.now(UTC))
    digest = sha256(content).hexdigest()
    with _reserve(output_dir, review.campaign, digest, name, len(grants)) as (fd, used):
        attempts: list[dict[str, object]] = []
        rate_limited_hosts: set[str] = set()
        dispatched = 0
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=REQUEST_TIMEOUT,
            headers={"accept": "application/json", "accept-encoding": "identity"},
        ) as client:
            for grant in grants:
                uri = ROUTES[grant.route].url
                host = httpx.URL(uri).host
                now = datetime.now(UTC)
                if not _collection_allowed(grant, now):
                    result = "collection_grant_expired"
                elif host in rate_limited_hosts:
                    result = "provider_rate_limit_skipped"
                else:
                    dispatched += 1
                    attempt = await _attempt(client, grant)
                    if attempt.get("http_status") == 429:
                        rate_limited_hosts.add(host)
                    attempts.append(attempt)
                    continue
                attempts.append(
                    {
                        "uri": uri,
                        "route": grant.route,
                        "checked_at": now.isoformat(),
                        "result": result,
                    }
                )
        receipt = {
            "schema_version": 1,
            "campaign": review.campaign,
            "round": name,
            "review_sha256": digest,
            "attempts_reserved": used,
            "attempts_dispatched": dispatched,
            "attempts": to_jsonable_python(attempts),
        }
        _write_once(output_dir / f"{name}.json", receipt, fd)
        return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(dest="action", required=True)
    collection = action.add_parser("collect")
    collection.add_argument("--review", type=Path, required=True)
    collection.add_argument("--output-dir", type=Path, required=True)
    collection.add_argument("--round", required=True)
    replay_action = action.add_parser("replay")
    replay_action.add_argument("--input", type=Path, required=True)
    replay_action.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "collect":
            report = asyncio.run(collect(args.review, args.output_dir, args.round))
            print(_json_text(report), end="")
            return 0
        complete, report = replay(args.input, args.as_of)
        print(_json_text(report), end="")
        return 0 if complete else 2
    except EvidenceError as exc:
        print(_json_text({"error": str(exc)}), file=sys.stderr, end="")
    except OSError:
        print(_json_text({"error": "local_evidence_io_failed"}), file=sys.stderr, end="")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
