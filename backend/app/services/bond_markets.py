"""Read and requalify the current bond version without provider access."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import Select, and_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.schema_contract import SUPPORTED, SchemaAdmissionError
from app.models.bond import BondInputVersion, BondIssue
from app.models.bond_payment import BondContractHead, BondContractReview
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
from app.services.bond_payment_rules import ContractReviewPacket, schedule_fingerprint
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
    contract_valid_until: datetime | None = None
    contract_review_id: int | None = None
    contract_review: BondContractReview | None = None

    @property
    def decision(self) -> str:
        return self.session.state if self.qualification.allowed else self.qualification.reason

    @property
    def valid_until(self) -> datetime | None:
        evidence = self.qualification.evidence
        if evidence is None or self.session.closes_at is None or self.packet is None:
            return None
        until = min(
            evidence.expires_at, self.session.closes_at, self.packet.order_calendar.valid_until
        )
        return min(until, self.contract_valid_until) if self.contract_valid_until else until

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


def retained_bond_input(issue: BondIssue, version: BondInputVersion) -> BondInputPacket:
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


def contract_refusal(
    head: BondContractHead | None, review: BondContractReview | None, as_of: datetime
) -> str | None:
    if head is not None and head.hold_review_id is not None:
        return "contract_review_hold"
    if head is None or review is None or as_of < max(head.changed_at, review.verified_at):
        return "contract_review_unavailable"
    if review.valid_until <= as_of:
        return "contract_review_expired"
    return None


def contract_price_refusal(issue: BondIssue, review: BondContractReview) -> str | None:
    """Use current standing for corporate model marks independently of cash authority."""
    if issue.category != "corporate":
        return None
    try:
        packet = ContractReviewPacket.model_validate_json(json.dumps(review.payload))
    except ValueError:
        return "contract_review_unavailable"
    return None if packet.terms.review.high_grade else "terms_unsupported"


def _price_state(
    issue: BondIssue, version: BondInputVersion | None, as_of: datetime
) -> BondMarketState:
    unavailable = BondOrderSession("order_calendar_unavailable")
    if version is None:
        return BondMarketState(
            issue, None, None, Qualification("observation_missing"), unavailable, None, as_of
        )
    try:
        packet = retained_bond_input(issue, version)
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


def bond_market_state(
    issue: BondIssue,
    version: BondInputVersion | None,
    as_of: datetime,
    contract: tuple[BondContractHead | None, BondContractReview | None] | None = None,
) -> BondMarketState:
    state = _price_state(issue, version, as_of)
    if contract is None:
        return state
    head, review = contract
    refusal = contract_refusal(head, review, as_of)
    if review is None or refusal is not None:
        return replace(
            state,
            qualification=Qualification(refusal or "contract_review_unavailable"),
            display_price=None,
        )
    if price_refusal := contract_price_refusal(issue, review):
        return replace(state, qualification=Qualification(price_refusal), display_price=None)
    if (
        state.packet
        and schedule_fingerprint(state.packet.issue.terms) != review.schedule_fingerprint
    ):
        return replace(
            state, qualification=Qualification("contract_terms_conflict"), display_price=None
        )
    return replace(
        state,
        contract_valid_until=review.valid_until,
        contract_review_id=review.id,
        contract_review=review,
    )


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
    stmt = _current_inputs().where(BondIssue.issue_key == issue_key)
    states = await _market_states(db, stmt, as_of)
    return states[0] if states else None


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
    return await _market_states(db, stmt.limit(20), as_of)


async def _market_states(
    db: AsyncSession, stmt: Select[tuple[BondIssue, BondInputVersion]], as_of: datetime
) -> list[BondMarketState]:
    versions = (await db.scalars(text("SELECT version_num FROM public.alembic_version"))).all()
    if versions == ["0030"]:
        rows = (await db.execute(stmt)).tuples()
        return [bond_market_state(issue, version, as_of) for issue, version in rows]
    if len(versions) != 1 or versions[0] not in SUPPORTED["bond_payment"]:
        raise SchemaAdmissionError("incompatible_schema")
    current = (
        stmt.add_columns(BondContractHead, BondContractReview)
        .outerjoin(BondContractHead, BondContractHead.issue_id == BondIssue.id)
        .outerjoin(BondContractReview, BondContractReview.id == BondContractHead.review_id)
    )
    current_rows = (await db.execute(current)).tuples()
    return [
        bond_market_state(issue, version, as_of, (head, review))
        for issue, version, head, review in current_rows
    ]
