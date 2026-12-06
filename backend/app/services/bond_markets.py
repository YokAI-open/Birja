"""Read and requalify the current bond version without provider access."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bond import BondInputVersion, BondIssue
from app.services.bond_authority import (
    NEW_YORK,
    ORDER_CLOSE,
    ORDER_OPEN,
    REGISTERED_BONDS,
    BondInputPacket,
    BondOrderCalendar,
    evaluate_bond_input,
    registered_bond,
)
from app.services.bond_qualification import BondPrice, Qualification

SessionState = Literal["open", "market_closed", "order_calendar_unavailable"]


@dataclass(frozen=True, slots=True)
class BondOrderSession:
    state: SessionState
    closes_at: datetime | None = None
    next_open_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class BondMarketState:
    issue: BondIssue
    version: BondInputVersion | None
    packet: BondInputPacket | None
    qualification: Qualification
    session: BondOrderSession
    display_price: BondPrice | None
    as_of: datetime

    @property
    def decision(self) -> str:
        return self.session.state if self.qualification.allowed else self.qualification.reason

    @property
    def valid_until(self) -> datetime | None:
        evidence = self.qualification.evidence
        if evidence is None or self.session.closes_at is None or self.packet is None:
            return None
        return min(
            evidence.expires_at, self.session.closes_at, self.packet.order_calendar.valid_until
        )

    @property
    def next_coupon_date(self) -> date | None:
        if self.packet is None:
            return None
        day = self.as_of.astimezone(NEW_YORK).date()
        return next(
            (
                payment.payment_date
                for payment in self.packet.issue.terms.schedule
                if payment.payment_date > day
            ),
            None,
        )


def bond_clock() -> datetime:
    return datetime.now(UTC)


def _in_utc(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, NEW_YORK).astimezone(UTC)


def bond_order_session(calendar: BondOrderCalendar, as_of: datetime) -> BondOrderSession:
    if not calendar.covers(as_of):
        return BondOrderSession("order_calendar_unavailable")
    day = as_of.astimezone(NEW_YORK).date()
    early = {close.day: close.at for close in calendar.early_closes}
    if day.weekday() < 5 and day not in calendar.closed_dates:
        starts = _in_utc(day, ORDER_OPEN)
        closes = _in_utc(day, early.get(day, ORDER_CLOSE))
        if starts <= as_of < closes:
            return BondOrderSession("open", closes_at=closes)
    while day <= calendar.coverage_end:
        if day.weekday() < 5 and day not in calendar.closed_dates:
            next_open = _in_utc(day, ORDER_OPEN)
            if next_open >= calendar.valid_until:
                break
            if next_open > as_of:
                return BondOrderSession("market_closed", next_open_at=next_open)
        day += timedelta(days=1)
    return BondOrderSession("market_closed")


def _packet(issue: BondIssue, version: BondInputVersion) -> BondInputPacket:
    packet = BondInputPacket.model_validate_json(json.dumps(version.payload))
    registered = registered_bond(packet)
    evidence = packet.issue
    if (
        (issue.issue_key, issue.category, issue.issuer)
        != (packet.issue_key, registered.category, registered.issuer)
        or version.issue_id != issue.id
        or version.digest != packet.digest()
        or (
            version.source_digest,
            version.terms_revision,
            version.source_id,
            version.source_version,
            version.observed_on,
            version.calendar_version,
            version.policy_version,
        )
        != (
            evidence.observation.digest,
            evidence.terms.terms_revision,
            evidence.observation.source_id,
            evidence.observation.source_version,
            evidence.observation.observed_on,
            packet.order_calendar.version,
            evidence.policy.policy_version,
        )
    ):
        raise ValueError("Invalid retained bond version")
    return packet


def _state(issue: BondIssue, version: BondInputVersion | None, as_of: datetime) -> BondMarketState:
    unavailable = BondOrderSession("order_calendar_unavailable")
    if version is None:
        return BondMarketState(
            issue, None, None, Qualification("observation_missing"), unavailable, None, as_of
        )
    try:
        packet = _packet(issue, version)
    except ValueError:
        return BondMarketState(
            issue, version, None, Qualification("input_version_mismatch"), unavailable, None, as_of
        )
    session = bond_order_session(packet.order_calendar, as_of)
    if version.published_at > as_of:
        return BondMarketState(
            issue, version, packet, Qualification("observation_future"), session, None, as_of
        )
    qualified = evaluate_bond_input(packet, as_of)
    display_price = qualified.price
    if qualified.reason == "observation_expired" and session.state == "market_closed":
        # The expiry refusal follows verification of current terms and source display scope.
        # Preserve the last reviewed valuation date while keeping the order blocked.
        display_price = evaluate_bond_input(packet, version.published_at).price
    if display_price is not None and display_price.model_version != version.model_version:
        qualified = Qualification("input_version_mismatch")
        display_price = None
    return BondMarketState(issue, version, packet, qualified, session, display_price, as_of)


def _current_inputs() -> Select[tuple[BondIssue, BondInputVersion]]:
    return (
        select(BondIssue, BondInputVersion)
        .outerjoin(
            BondInputVersion,
            and_(
                BondInputVersion.id == BondIssue.active_input_version_id,
                BondInputVersion.issue_id == BondIssue.id,
            ),
        )
        .where(BondIssue.issue_key.in_(tuple(REGISTERED_BONDS)))
        .execution_options(populate_existing=True)
    )


async def load_bond_market_state(
    db: AsyncSession, issue_key: str, *, as_of: datetime
) -> BondMarketState | None:
    """Use a single statement snapshot of the requested issue and active pointer."""
    row = (
        (await db.execute(_current_inputs().where(BondIssue.issue_key == issue_key)))
        .tuples()
        .one_or_none()
    )
    return _state(row[0], row[1], as_of) if row is not None else None


async def search_bond_market_states(
    db: AsyncSession, query: str, *, as_of: datetime
) -> list[BondMarketState]:
    probe = query.strip()
    stmt = _current_inputs().order_by(BondIssue.issuer, BondIssue.issue_key)
    if probe:
        stmt = stmt.where(
            or_(
                BondIssue.issuer.icontains(probe, autoescape=True),
                BondIssue.issue_key.icontains(probe, autoescape=True),
            )
        )
    rows = (await db.execute(stmt.limit(20))).tuples()
    return [_state(issue, version, as_of) for issue, version in rows]
