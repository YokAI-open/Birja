"""Versioned issue identity and shared publication/confirmation authority."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.bond_qualification import (
    BondRefused,
    Cohort,
    EvidenceModel,
    HttpsReference,
    Label,
    Qualification,
    ReplayIssue,
    qualify_replay_issue,
)

NEW_YORK = ZoneInfo("America/New_York")
ORDER_OPEN = time(9, 30)
ORDER_CLOSE = time(16)
_ORDER_NAMESPACE = 0x424F4E44
_ORDER_SOURCE = "https://www.sifma.org/resources/guidelines/holiday-schedule"


@dataclass(frozen=True, slots=True)
class RegisteredBond:
    category: Cohort
    issuer: str
    symbol: str
    identifier: str


REGISTERED_BONDS = {
    "us-treasury-note-2029-10-15-4875": RegisteredBond(
        "treasury", "U.S. Treasury", "BONDUST1", "91282CRQ6"
    ),
    "northern-trust-note-2030-11-19-4150": RegisteredBond(
        "corporate", "Northern Trust Corporation", "BONDNTRS1", "US665859AY02"
    ),
}


class EarlyClose(EvidenceModel):
    day: date
    at: time


class BondOrderCalendar(EvidenceModel):
    version: Label
    source_url: HttpsReference
    reviewed_at: AwareDatetime
    valid_until: AwareDatetime
    coverage_start: date
    coverage_end: date
    closed_dates: Annotated[tuple[date, ...], Field(max_length=100)]
    early_closes: Annotated[tuple[EarlyClose, ...], Field(max_length=100)]

    @model_validator(mode="after")
    def validate_coverage(self) -> BondOrderCalendar:
        dates = self.closed_dates + tuple(close.day for close in self.early_closes)
        if (
            self.source_url != _ORDER_SOURCE
            or not self.version.strip()
            or not 0 <= (self.coverage_end - self.coverage_start).days <= 731
            or self.reviewed_at.utcoffset() != timedelta(0)
            or self.valid_until.utcoffset() != timedelta(0)
            or self.reviewed_at >= self.valid_until
            or len(set(dates)) != len(dates)
            or any(
                not self.coverage_start <= day <= self.coverage_end or day.weekday() > 4
                for day in dates
            )
            or any(
                close.at.tzinfo is not None or not ORDER_OPEN < close.at < ORDER_CLOSE
                for close in self.early_closes
            )
        ):
            raise ValueError("Invalid reviewed bond order calendar")
        return self

    def covers(self, as_of: datetime) -> bool:
        day = as_of.astimezone(NEW_YORK).date()
        return (
            self.reviewed_at <= as_of < self.valid_until
            and self.coverage_start <= day <= self.coverage_end
        )


class BondInputPacket(EvidenceModel):
    schema_version: Literal[1]
    issue: ReplayIssue
    order_calendar: BondOrderCalendar

    @property
    def issue_key(self) -> str:
        return self.issue.terms.issue_id

    def canonical_payload(self) -> dict[str, object]:
        payload = self.model_dump(mode="json")
        review = payload["issue"]["observation"]["use_review"]
        if review is not None:
            review["purposes"].sort()
        return payload

    def digest(self) -> str:
        return sha256(json.dumps(self.canonical_payload(), sort_keys=True).encode()).hexdigest()


def registered_bond(packet: BondInputPacket) -> RegisteredBond:
    terms = packet.issue.terms
    registered = REGISTERED_BONDS.get(packet.issue_key)
    if registered is None or (terms.identifier, terms.cohort) != (
        registered.identifier,
        registered.category,
    ):
        raise BondRefused("unknown_bond_issue")
    return registered


def evaluate_bond_input(packet: BondInputPacket, as_of: datetime) -> Qualification:
    """Use the approved per-source freshness caps independently of order windows."""
    policy = packet.issue.policy
    expected = (None, 1, 7) if policy.cohort == "treasury" else (10, 2, 50)
    if (
        policy.publication_time != time(18)
        or (
            policy.monthly_release_business_day,
            policy.grace_business_days,
            policy.max_age_days,
        )
        != expected
    ):
        return Qualification("invalid_freshness_policy")
    return qualify_replay_issue(packet.issue, as_of)


async def lock_bond_issue(db: AsyncSession, issue_key: str) -> None:
    """Serialize use of the active pointer with restricted publisher writers."""
    key = int.from_bytes(sha256(issue_key.encode()).digest()[:4], "big", signed=True)
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :issue)"),
        {"namespace": _ORDER_NAMESPACE, "issue": key},
    )
