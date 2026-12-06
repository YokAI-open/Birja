"""Exact ordinary dividend facts admitted by a reviewed provider or issuer packet."""

import re
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
    model_validator,
)

from app.services.stock_admission import ProductAdmission, evaluate_admission

MAX_DIVIDEND_EVIDENCE = 128
DIVIDEND_EVIDENCE_FIELDS = frozenset(
    {
        "currency",
        "rate",
        "ex_date",
        "record_date",
        "payable_date",
        "sub_type",
        "foreign",
        "special",
        "due_bills",
        "dividend_evidence",
    }
)
_UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
_ExactId = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")]


class ReviewedDividend(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    provider_event_id: str = Field(pattern=_UUID)
    provider_asset_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
    symbol: str = Field(pattern=r"^[A-Z0-9.\-]{1,14}$")
    exchange: Literal["XNYS", "XNAS"]
    catalog_id: _ExactId | None = None
    listing_id: _ExactId | None = None
    process_date: date
    ex_date: date
    record_date: date
    payable_date: date
    rate: Decimal
    currency: Literal["USD"]
    subtype: Literal["ordinary"]
    foreign: StrictBool
    special: StrictBool
    due_bills: StrictBool
    source: Literal["issuer_exchange", "provider_semantics"]
    evidence_ref: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
    evidence_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewed_at: datetime
    valid_until: datetime
    cusip: str | None = Field(default=None, pattern=r"^[0-9A-Z]{9}$")
    isin: str | None = Field(default=None, pattern=r"^[A-Z]{2}[0-9A-Z]{9}[0-9]$")

    @field_validator("process_date", "ex_date", "record_date", "payable_date", mode="before")
    @classmethod
    def civil_date(cls, value: object) -> date:
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
            raise ValueError("reviewed date requires ISO civil date")
        return date.fromisoformat(value)

    @field_validator("reviewed_at", "valid_until", mode="before")
    @classmethod
    def utc_timestamp(cls, value: object) -> datetime:
        if not isinstance(value, str) or len(value) > 40 or "T" not in value:
            raise ValueError("reviewed timestamp requires ISO UTC")
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() != timedelta(0):
            raise ValueError("reviewed timestamp requires ISO UTC")
        return parsed

    @field_validator("rate", mode="before")
    @classmethod
    def exact_rate(cls, value: object) -> Decimal:
        if (
            not isinstance(value, str)
            or re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", value) is None
        ):
            raise ValueError("reviewed rate requires a bounded decimal string")
        rate = Decimal(value)
        if rate <= 0:
            raise ValueError("reviewed rate must be positive")
        return rate

    @model_validator(mode="after")
    def ordinary_terms(self) -> Self:
        if (
            self.foreign
            or self.special
            or self.due_bills
            or not self.ex_date <= self.record_date <= self.payable_date
            or self.reviewed_at >= self.valid_until
            or (self.catalog_id is None) != (self.listing_id is None)
            or any(
                int(identity) >= 2**63
                for identity in (self.catalog_id, self.listing_id)
                if identity
            )
        ):
            raise ValueError("inconsistent reviewed ordinary cash terms")
        return self

    def matches_listing(
        self,
        provider_asset_id: str | None,
        exchange: str,
        catalog_id: str | None,
        listing_id: str | None,
    ) -> bool:
        return (self.provider_asset_id, self.exchange, self.catalog_id, self.listing_id) == (
            provider_asset_id,
            exchange,
            catalog_id,
            listing_id,
        )


def current_dividend_evidence(
    records: object, *, reviewed_at: datetime, at: datetime
) -> tuple[ReviewedDividend, ...]:
    """Malformed or duplicate entries cannot suppress another valid event."""
    if not isinstance(records, list) or len(records) > MAX_DIVIDEND_EVIDENCE:
        return ()
    identities = Counter(
        record["provider_event_id"]
        for record in records
        if isinstance(record, dict) and isinstance(record.get("provider_event_id"), str)
    )
    results = []
    for record in records:
        try:
            evidence = ReviewedDividend.model_validate(record)
        except ValidationError:
            continue
        if identities[evidence.provider_event_id] == 1 and (
            evidence.reviewed_at <= reviewed_at <= at < evidence.valid_until
        ):
            results.append(evidence)
    return tuple(results)


def featured_dividend_evidence(
    admission: ProductAdmission, *, at: datetime, account: str, server: str
) -> tuple[ReviewedDividend, ...]:
    if (
        admission.reviewed_at is None
        or not all(
            evaluate_admission(
                admission,
                "actions",
                purpose,
                at,
                account=account,
                server=server,
                feed="alpaca-corporate-actions",
            ).allowed
            for purpose in ("collection", "derived", "retention")
        )
        or not set(admission.allowed_fields) >= DIVIDEND_EVIDENCE_FIELDS
    ):
        return ()
    return tuple(
        evidence
        for evidence in current_dividend_evidence(
            admission.scope.get("dividend_evidence"), reviewed_at=admission.reviewed_at, at=at
        )
        if evidence.catalog_id is None
        and evidence.symbol in admission.scope["rest_symbols"]
        and (evidence.cusip is None or "cusip" in admission.allowed_fields)
        and (evidence.isin is None or "isin" in admission.allowed_fields)
    )
