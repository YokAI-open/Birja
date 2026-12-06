"""Collect reviewed public bond inputs or replay a local qualification bundle."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from pydantic_core import to_jsonable_python

from app.services.accounts import STARTING_CASH
from app.services.bond_qualification import (
    CurveObservation,
    FreshnessPolicy,
    IssueTerms,
    Qualification,
    qualify_issue,
)

SourceId = Literal["fiscal_data_v2", "fiscal_data_legacy", "treasury_cmt", "treasury_hqm_eom"]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
HttpsReference = Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=1024)]
Label = Annotated[str, Field(min_length=1, max_length=512)]
_API = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/"
_MAX_INPUT_BYTES = 1024 * 1024
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_REQUEST_TIMEOUT = 15
_COLLECTION_TIMEOUT = 180
_MAX_ATTEMPTS = 8
_RETRY_WAIT = 0.25
_MAX_RETRY_AFTER = 5
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_REQUIRED_USES = frozenset({"collection", "display", "derivation", "retention"})
_DECIMAL_KEYS = frozenset(
    {"tenor_years", "rate_percent", "coupon_percent", "minimum_face", "face_increment"}
)
_EASTERN = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Endpoint:
    source_id: SourceId
    url: str
    media_type: str
    suffix: str


ENDPOINTS = (
    Endpoint(
        "fiscal_data_v2", f"{_API}treasury_securities_auctions_v2", "application/json", "json"
    ),
    Endpoint("fiscal_data_legacy", f"{_API}auctions_query", "application/json", "json"),
    Endpoint(
        "treasury_cmt",
        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml",
        "application/xml",
        "xml",
    ),
    Endpoint(
        "treasury_hqm_eom",
        "https://home.treasury.gov/system/files/226/hqmeom_24_28.xls",
        "application/vnd.ms-excel",
        "xls",
    ),
)


class EvidenceError(ValueError):
    def __init__(self, reason: str, *, retry_after: float | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CollectionGrant(EvidenceModel):
    source_id: SourceId
    scope_reference: HttpsReference
    reviewed_at: AwareDatetime
    valid_until: AwareDatetime
    purposes: frozenset[str]


class CollectionReview(EvidenceModel):
    schema_version: Literal[1]
    treasury_identifier: Annotated[str, Field(pattern=r"^[A-Z0-9]{9}$")]
    grants: Annotated[tuple[CollectionGrant, ...], Field(min_length=4, max_length=4)]
    treasury_cmt_month: str | None = None


class SourceReference(EvidenceModel):
    publisher: Label
    source_url: HttpsReference
    source_version: Label
    sha256: Digest
    locator: Label
    scope_reference: HttpsReference


class ReplayIssue(EvidenceModel):
    terms: IssueTerms
    terms_sources: Annotated[tuple[SourceReference, ...], Field(min_length=1, max_length=8)]
    observation: CurveObservation
    benchmark: SourceReference
    policy: FreshnessPolicy


class ReplayInput(EvidenceModel):
    schema_version: Literal[1]
    as_of: AwareDatetime
    issues: Annotated[tuple[ReplayIssue, ...], Field(max_length=2)]


def _json_text(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("invalid_input")
        if key in _DECIMAL_KEYS and value is not None and not isinstance(value, str):
            raise EvidenceError("invalid_input")
        result[key] = value
    return result


def _refuse_noninteger(value: str) -> object:
    raise EvidenceError("invalid_input")


def _read_input(path: Path) -> bytes:
    with path.open("rb") as stream:
        content = stream.read(_MAX_INPUT_BYTES + 1)
    if len(content) > _MAX_INPUT_BYTES:
        raise EvidenceError("input_too_large")
    json.loads(
        content,
        object_pairs_hook=_strict_object,
        parse_float=_refuse_noninteger,
        parse_constant=_refuse_noninteger,
    )
    return content


def terms_revision(item: ReplayIssue) -> str:
    """Bind the normalized contract and its reviewed source locators."""
    data = item.model_dump(mode="json", include={"terms", "terms_sources"})
    data["terms"].pop("review")
    data["terms"].pop("terms_revision")
    return sha256(_json_text(data).encode()).hexdigest()


def _utc(value: datetime) -> bool:
    return value.utcoffset() == timedelta(0)


def _quote(item: ReplayIssue, as_of: datetime) -> Qualification:
    quote_source = next(
        (
            endpoint
            for endpoint in ENDPOINTS[2:]
            if endpoint.source_id == item.observation.source_id
        ),
        None,
    )
    if item.terms.terms_revision != terms_revision(item):
        return Qualification("terms_revision_mismatch")
    if (
        quote_source is None
        or item.benchmark.source_url.split("?", 1)[0] != quote_source.url
        or item.benchmark.source_version != item.observation.source_version
        or item.benchmark.sha256 != item.observation.digest
    ):
        return Qualification("benchmark_mismatch")
    return qualify_issue(
        item.terms, item.observation, item.policy, as_of=as_of, starting_cash=STARTING_CASH
    )


def replay(path: Path, as_of: datetime) -> tuple[bool, dict[str, object]]:
    content = _read_input(path)
    bundle = ReplayInput.model_validate_json(content)
    if not _utc(bundle.as_of) or not _utc(as_of) or as_of != bundle.as_of:
        raise EvidenceError("as_of_mismatch")
    if {item.terms.cohort for item in bundle.issues} != {"treasury", "corporate"}:
        raise EvidenceError("both_cohorts_required")
    results = [_quote(item, as_of) for item in bundle.issues]
    complete = all(result.allowed for result in results)
    return complete, {
        "schema_version": 1,
        "as_of": as_of.isoformat(),
        "input_sha256": sha256(content).hexdigest(),
        "complete": complete,
        "issues": to_jsonable_python(results),
    }


def _review_scope(review: CollectionReview, now: datetime) -> dict[SourceId, CollectionGrant]:
    grants = {grant.source_id: grant for grant in review.grants}
    if set(grants) != {source.source_id for source in ENDPOINTS}:
        raise EvidenceError("collection_use_unreviewed")
    for grant in grants.values():
        if (
            grant.purposes != _REQUIRED_USES
            or not _utc(grant.reviewed_at)
            or not _utc(grant.valid_until)
            or not grant.reviewed_at <= now < grant.valid_until
        ):
            raise EvidenceError("collection_use_unreviewed")
    return grants


def _parameters(
    source: Endpoint, treasury_identifier: str, cmt_month: str
) -> dict[str, str] | None:
    if source.source_id.startswith("fiscal_data_"):
        return {"filter": f"cusip:eq:{treasury_identifier}", "page[size]": "100"}
    if source.source_id == "treasury_cmt":
        return {
            "data": "daily_treasury_yield_curve",
            "field_tdr_date_value_month": cmt_month,
        }
    return None


def _retry_delay(value: str | None) -> float | None:
    if not value:
        return _RETRY_WAIT
    if value.isascii() and value.isdecimal():
        if len(value) > 4:
            return None
        seconds = float(value)
    else:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        except ValueError, TypeError, OverflowError:
            return None
    return max(_RETRY_WAIT, seconds) if seconds <= _MAX_RETRY_AFTER else None


def _validate_payload(source: Endpoint, body: bytes) -> None:
    try:
        match source.suffix:
            case "json":
                data = json.loads(body)
                valid = isinstance(data, dict) and isinstance(data.get("data"), list)
            case "xml":
                document = body.decode("utf-8")
                if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", document, re.IGNORECASE):
                    raise EvidenceError("unexpected_source_format")
                # The input is capped and declarations that expand entities are rejected.
                root = ElementTree.fromstring(document)  # noqa: S314
                valid = root.tag == "{http://www.w3.org/2005/Atom}feed"
            case _:
                valid = body.startswith(bytes.fromhex("d0cf11e0a1b11ae1"))
    except ValueError, ElementTree.ParseError, RecursionError:
        raise EvidenceError("unexpected_source_format") from None
    if not valid:
        raise EvidenceError("unexpected_source_format")


async def _fetch(
    client: httpx.AsyncClient, source: Endpoint, parameters: dict[str, str] | None
) -> tuple[bytes, dict[str, object]]:
    client.cookies.clear()
    try:
        async with (
            asyncio.timeout(_REQUEST_TIMEOUT),
            client.stream("GET", source.url, params=parameters) as response,
        ):
            status = response.status_code
            if status != 200:
                delay = _retry_delay(response.headers.get("Retry-After"))
                raise EvidenceError(
                    f"http_{status}", retry_after=delay if status in _RETRY_STATUS else None
                )
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise EvidenceError("unexpected_content_encoding")
            media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media_type != source.media_type:
                raise EvidenceError("unexpected_source_format")
            size = response.headers.get("content-length")
            if size is not None:
                if not size.isascii() or not size.isdecimal() or len(size) > 10:
                    raise EvidenceError("invalid_content_length")
                if int(size) > _MAX_RESPONSE_BYTES:
                    raise EvidenceError("response_too_large")
            buffer = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65536):
                if len(buffer) + len(chunk) > _MAX_RESPONSE_BYTES:
                    raise EvidenceError("response_too_large")
                buffer.extend(chunk)
            body = bytes(buffer)
            _validate_payload(source, body)
            return body, {
                "source_id": source.source_id,
                "source_url": str(response.request.url),
                "http_status": status,
                "acquired_at": datetime.now(UTC).isoformat(),
                "response_date": response.headers.get("Date"),
                "last_modified": response.headers.get("Last-Modified"),
                "sha256": sha256(body).hexdigest(),
                "bytes": len(body),
            }
    except TimeoutError, httpx.TimeoutException:
        raise EvidenceError("request_timeout", retry_after=_RETRY_WAIT) from None
    except httpx.TransportError:
        raise EvidenceError("request_transport_error", retry_after=_RETRY_WAIT) from None


async def collect(review_path: Path, output_dir: Path) -> tuple[bool, dict[str, object]]:
    review = CollectionReview.model_validate_json(_read_input(review_path))
    now = datetime.now(UTC)
    grants = _review_scope(review, now)
    month_start = now.astimezone(_EASTERN).date().replace(day=1)
    current_month = month_start.strftime("%Y%m")
    previous_month = (month_start - timedelta(days=1)).strftime("%Y%m")
    cmt_month = current_month if review.treasury_cmt_month is None else review.treasury_cmt_month
    if cmt_month not in {current_month, previous_month}:
        raise EvidenceError("collection_month_unreviewed")
    await asyncio.to_thread(output_dir.mkdir, mode=0o700)
    attempts = 0
    sources: list[dict[str, object]] = []
    errors: list[dict[str, str]] = []
    try:
        async with (
            asyncio.timeout(_COLLECTION_TIMEOUT),
            httpx.AsyncClient(
                trust_env=False,
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
                timeout=_REQUEST_TIMEOUT,
            ) as client,
        ):
            for endpoint in ENDPOINTS:
                parameters = _parameters(endpoint, review.treasury_identifier, cmt_month)
                for retry in (False, True):
                    if attempts >= _MAX_ATTEMPTS:
                        raise EvidenceError("attempt_budget_exhausted")
                    attempts += 1
                    try:
                        body, evidence = await _fetch(client, endpoint, parameters)
                    except EvidenceError as error:
                        if not retry and error.retry_after is not None:
                            await asyncio.sleep(error.retry_after)
                            continue
                        errors.append({"source_id": endpoint.source_id, "reason": error.reason})
                        break
                    name = f"{endpoint.source_id}.{endpoint.suffix}"
                    (output_dir / name).write_bytes(body)
                    evidence["file"] = name
                    evidence["scope_reference"] = grants[endpoint.source_id].scope_reference
                    sources.append(evidence)
                    break
    except TimeoutError:
        errors.append({"source_id": "collection", "reason": "collection_timeout"})
    complete = len(sources) == len(ENDPOINTS) and not errors
    receipt: dict[str, object] = {
        "schema_version": 1,
        "complete": complete,
        "treasury_identifier": review.treasury_identifier,
        "started_at": now.isoformat(),
        "attempts": attempts,
        "sources": sources,
        "errors": errors,
    }
    (output_dir / "collection.json").write_text(_json_text(receipt) + "\n", encoding="utf-8")
    return complete, receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collection = commands.add_parser("collect")
    collection.add_argument("--review", type=Path, required=True)
    collection.add_argument("--output-dir", type=Path, required=True)
    playback = commands.add_parser("replay")
    playback.add_argument("--input", type=Path, required=True)
    playback.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            complete, result = asyncio.run(collect(args.review, args.output_dir))
        else:
            complete, result = replay(args.input, args.as_of)
    except EvidenceError as error:
        print(_json_text({"complete": False, "reason": error.reason}), file=sys.stderr)
        return 1
    except OSError, ValueError, RecursionError:
        print(_json_text({"complete": False, "reason": "invalid_input"}), file=sys.stderr)
        return 1
    print(_json_text(result))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
