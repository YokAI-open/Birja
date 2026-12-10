"""Review or publish normalized bond price and contractual evidence."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.connection import database_connect_args
from app.db.portfolio_migrate import require_migrator, require_source
from app.db.schema_contract import SUPPORTED, SchemaAdmissionError, require_schema
from app.models.bond import BondInputVersion, BondIssue
from app.models.bond_payment import BondContractHead, BondContractReview, BondObligation
from app.models.price import Coin
from app.services.bond_authority import (
    REGISTERED_BONDS,
    BondInputPacket,
    RegisteredBond,
    evaluate_bond_input,
    lock_bond_issue,
    registered_bond,
)
from app.services.bond_markets import contract_price_refusal, contract_refusal, retained_bond_input
from app.services.bond_payment_rules import (
    ContractReviewPacket,
    ContractSchedule,
    derive_contract_schedule,
    schedule_fingerprint,
)
from app.services.bond_qualification import BondPrice, BondRefused, terms_revision
from app.tasks.bond_qualification import read_evidence_json


@dataclass(frozen=True, slots=True)
class BondPublication:
    issue_key: str
    version_id: int | None
    digest: str
    changed: bool
    contract_review_id: int | None = None
    refusal: str | None = None


@dataclass(frozen=True, slots=True)
class ContractPublication:
    issue_key: str
    review_id: int
    changed: bool
    held: bool


@dataclass(frozen=True, slots=True, repr=False)
class _OperatorConnection:
    env: str
    database_url: str
    database_ssl_ca_file: str | None


def review_bond_input(packet: BondInputPacket, as_of: datetime) -> BondPrice:
    registered_bond(packet)
    result = evaluate_bond_input(packet, as_of)
    if result.price is None:
        raise BondRefused(result.reason)
    if not packet.order_calendar.covers(as_of):
        raise BondRefused("order_calendar_unavailable")
    return result.price


def _registered_contract(packet: ContractReviewPacket) -> RegisteredBond:
    registered = REGISTERED_BONDS.get(packet.issue_key)
    if registered is None or (packet.terms.identifier, packet.terms.cohort) != (
        registered.identifier,
        registered.category,
    ):
        raise BondRefused("unknown_bond_issue")
    return registered


async def _issue(db: AsyncSession, issue_key: str, registered: RegisteredBond) -> BondIssue:
    current = await db.scalar(
        select(BondIssue)
        .where(BondIssue.issue_key == issue_key)
        .execution_options(populate_existing=True)
    )
    if current is not None:
        if current.category != registered.category or current.issuer != registered.issuer:
            raise BondRefused("issue_registry_mismatch")
        return current
    coin = await db.scalar(
        select(Coin).where(Coin.asset_class == "bond", Coin.symbol == registered.symbol)
    )
    if coin is None:
        coin = Coin(
            asset_class="bond",
            symbol=registered.symbol,
            name=registered.issuer,
            sort_order=0,
            is_active=True,
        )
        db.add(coin)
        await db.flush()
    issue = BondIssue(
        issue_key=issue_key,
        coin_id=coin.id,
        category=registered.category,
        issuer=registered.issuer,
    )
    db.add(issue)
    await db.flush()
    return issue


def _check_progression(active: BondInputVersion, packet: BondInputPacket) -> None:
    if packet.issue.observation.observed_on < active.observed_on:
        raise BondRefused("observation_regressed")
    old = BondInputPacket.model_validate_json(json.dumps(active.payload))
    earlier = old.issue.observation
    incoming = packet.issue.observation
    if incoming.observed_on == earlier.observed_on:
        if incoming.digest != earlier.digest and incoming.acquired_at <= earlier.acquired_at:
            raise BondRefused("observation_conflict")
        if incoming.digest == earlier.digest and incoming.points != earlier.points:
            raise BondRefused("observation_conflict")
    if (
        incoming.acquired_at < earlier.acquired_at
        or packet.issue.terms.review.reviewed_at < old.issue.terms.review.reviewed_at
        or packet.order_calendar.reviewed_at < old.order_calendar.reviewed_at
    ):
        raise BondRefused("review_regressed")


async def _active_input(db: AsyncSession, issue: BondIssue) -> BondInputVersion | None:
    if issue.active_input_version_id is None:
        return None
    active = await db.get(BondInputVersion, issue.active_input_version_id, populate_existing=True)
    if active is None or active.issue_id != issue.id:
        raise BondRefused("active_version_mismatch")
    return active


async def _contract_head(
    db: AsyncSession, issue_id: int
) -> tuple[BondContractHead | None, BondContractReview | None]:
    row = (
        (
            await db.execute(
                select(BondContractHead, BondContractReview)
                .outerjoin(BondContractReview, BondContractReview.id == BondContractHead.review_id)
                .where(BondContractHead.issue_id == issue_id)
                .execution_options(populate_existing=True)
            )
        )
        .tuples()
        .one_or_none()
    )
    return (row[0], row[1]) if row is not None else (None, None)


async def _retained_fingerprint(db: AsyncSession, issue: BondIssue) -> str | None:
    active = await _active_input(db, issue)
    if active is None:
        return None
    try:
        retained = retained_bond_input(issue, active).issue
    except ValueError:
        raise BondRefused("contract_lineage_unavailable") from None
    if retained.terms.terms_revision != terms_revision(retained):
        raise BondRefused("contract_lineage_unavailable")
    return schedule_fingerprint(retained.terms)


def _new_review(
    issue: BondIssue, packet: ContractReviewPacket, schedule: ContractSchedule
) -> BondContractReview:
    payload = packet.model_dump(mode="json")
    evidence = {
        "terms_sources": payload["terms_sources"],
        "banking_calendar": payload["banking_calendar"],
    }
    digest = sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    return BondContractReview(
        issue_id=issue.id,
        terms_revision=packet.terms.terms_revision,
        schedule_fingerprint=schedule.fingerprint,
        source_id=packet.banking_calendar.kind,
        source_version=packet.terms.terms_revision,
        source_digest=digest,
        review_scope=packet.review_scope,
        verified_at=packet.terms.review.reviewed_at,
        valid_until=packet.terms.review.valid_until,
        payload=payload,
        evidence=evidence,
    )


async def _publish_contract(
    db: AsyncSession, issue: BondIssue, packet: ContractReviewPacket, as_of: datetime
) -> ContractPublication:
    schedule = derive_contract_schedule(packet, as_of=as_of)
    head, current = await _contract_head(db, issue.id)
    hold = (
        await db.get(BondContractReview, head.hold_review_id)
        if head is not None and head.hold_review_id is not None
        else None
    )
    latest = hold or current
    incoming = _new_review(issue, packet, schedule)
    if latest is not None:
        if incoming.payload == latest.payload:
            return ContractPublication(issue.issue_key, latest.id, False, hold is not None)
        if incoming.verified_at < latest.verified_at or (
            head is not None and as_of < head.changed_at
        ):
            raise BondRefused("contract_review_regressed")

    original = (
        current.schedule_fingerprint
        if current is not None
        else await _retained_fingerprint(db, issue)
    )
    hold_reason = schedule.hold_reason
    if original is not None and original != schedule.fingerprint:
        hold_reason = "contract_terms_conflict"
    if hold_reason is None:
        if hold is not None and packet.resolves_review_id != hold.id:
            return ContractPublication(issue.issue_key, hold.id, False, True)
        if hold is None and packet.resolves_review_id is not None:
            raise BondRefused("contract_hold_mismatch")
        if latest is not None and incoming.verified_at == latest.verified_at:
            raise BondRefused("contract_review_regressed")

    db.add(incoming)
    await db.flush()
    if head is None:
        head = BondContractHead(issue_id=issue.id)
        db.add(head)
    head.changed_at = as_of
    if hold_reason is not None:
        head.hold_review_id = incoming.id
        head.hold_reason = hold_reason
    else:
        head.review_id = incoming.id
        head.hold_review_id = None
        head.hold_reason = None
        if current is None:
            db.add_all(
                BondObligation(issue_id=issue.id, review_id=incoming.id, **asdict(slot))
                for slot in schedule.obligations
            )
    return ContractPublication(issue.issue_key, incoming.id, True, hold_reason is not None)


async def publish_bond_contract(
    db: AsyncSession,
    packet: ContractReviewPacket,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ContractPublication:
    """Admit reviewed obligations without requiring observations or an order calendar."""
    conn = await db.connection()
    await require_migrator(conn)
    await require_schema(conn, consumer="bond_payment")
    registered = _registered_contract(packet)
    await lock_bond_issue(db, packet.issue_key)
    as_of = clock()
    return await _publish_contract(
        db, await _issue(db, packet.issue_key, registered), packet, as_of
    )


async def _publish_price(
    db: AsyncSession,
    issue: BondIssue,
    packet: BondInputPacket,
    digest: str,
    as_of: datetime,
    contract_review_id: int | None,
) -> BondPublication:
    price = review_bond_input(packet, as_of)
    active = await _active_input(db, issue)
    if active is not None:
        if active.digest == digest:
            return BondPublication(issue.issue_key, active.id, digest, False, contract_review_id)
        _check_progression(active, packet)
    existing = await db.scalar(
        select(BondInputVersion.id).where(
            BondInputVersion.issue_id == issue.id, BondInputVersion.digest == digest
        )
    )
    if existing is not None:
        raise BondRefused("superseded_input")
    evidence = packet.issue
    version = BondInputVersion(
        issue_id=issue.id,
        digest=digest,
        source_digest=evidence.observation.digest,
        terms_revision=evidence.terms.terms_revision,
        source_id=evidence.observation.source_id,
        source_version=evidence.observation.source_version,
        observed_on=evidence.observation.observed_on,
        model_version=price.model_version,
        calendar_version=packet.order_calendar.version,
        policy_version=evidence.policy.policy_version,
        published_at=as_of,
        payload=packet.canonical_payload(),
    )
    db.add(version)
    await db.flush()
    issue.active_input_version_id = version.id
    return BondPublication(issue.issue_key, version.id, digest, True, contract_review_id)


async def publish_bond_input(
    db: AsyncSession,
    packet: BondInputPacket,
    *,
    contract: ContractReviewPacket | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> BondPublication:
    """Publish a quote against current terms, admitting the proof when supplied."""
    conn = await db.connection()
    await require_migrator(conn)
    revision = await require_schema(conn, consumer="bond")
    contract_aware = revision in SUPPORTED["bond_payment"]
    registered = registered_bond(packet)
    if contract is not None and (
        _registered_contract(contract) != registered or not contract_aware
    ):
        raise BondRefused("contract_packet_mismatch")
    await lock_bond_issue(db, packet.issue_key)
    as_of = clock()
    issue = await _issue(db, packet.issue_key, registered)
    digest = packet.digest()
    posted: ContractPublication | None = None
    try:
        review_id = None
        if contract_aware:
            if contract is not None:
                posted = await _publish_contract(db, issue, contract, as_of)
            head, review = await _contract_head(db, issue.id)
            refusal = contract_refusal(head, review, as_of)
            if review is None or refusal is not None:
                raise BondRefused(refusal or "contract_review_unavailable")
            if price_refusal := contract_price_refusal(issue, review):
                raise BondRefused(price_refusal)
            if schedule_fingerprint(packet.issue.terms) != review.schedule_fingerprint:
                raise BondRefused("contract_terms_conflict")
            review_id = review.id
        return await _publish_price(db, issue, packet, digest, as_of, review_id)
    except BondRefused as exc:
        if posted is None:
            raise
        # A refused price cannot roll back independent reviewed terms or their conflict hold.
        return BondPublication(issue.issue_key, None, digest, False, posted.review_id, exc.reason)


async def _publish(
    packet: BondInputPacket | ContractReviewPacket, contract: ContractReviewPacket | None
) -> BondPublication | ContractPublication:
    require_source()
    url = os.environ.get("BIRJA_BOND_DATABASE_URL", "")
    parsed = make_url(url)
    if (
        parsed.drivername != "postgresql+asyncpg"
        or parsed.username != "birja_migrator"
        or parsed.query
    ):
        raise BondRefused("restricted_migrator_required")
    settings = _OperatorConnection("prod", url, os.environ.get("DATABASE_SSL_CA_FILE"))
    engine = create_async_engine(
        url, connect_args=database_connect_args(settings, migration=True), hide_parameters=True
    )
    try:
        async with AsyncSession(engine) as db, db.begin():
            if isinstance(packet, ContractReviewPacket):
                return await publish_bond_contract(db, packet)
            return await publish_bond_input(db, packet, contract=contract)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("review", "publish", "review-contract", "publish-contract")
    )
    parser.add_argument("packet", type=Path, help="One reviewed normalized issue packet")
    parser.add_argument(
        "--contract", type=Path, help="Reviewed terms and payment calendar for quote publication"
    )
    args = parser.parse_args(argv)
    try:
        source = read_evidence_json(args.packet)
        result: dict[str, object]
        if args.command.endswith("-contract"):
            contract = ContractReviewPacket.model_validate_json(source)
            if args.command == "review-contract":
                _registered_contract(contract)
                schedule = derive_contract_schedule(contract, as_of=datetime.now(UTC))
                result = {
                    "issue_key": contract.issue_key,
                    "schedule_fingerprint": schedule.fingerprint,
                    "obligations": len(schedule.obligations),
                    "hold_reason": schedule.hold_reason,
                }
            else:
                result = asdict(asyncio.run(_publish(contract, None)))
        else:
            packet = BondInputPacket.model_validate_json(source)
            if args.command == "review":
                price = review_bond_input(packet, datetime.now(UTC))
                result = {
                    "issue_key": packet.issue_key,
                    "digest": packet.digest(),
                    "price_kind": price.price_kind,
                    "model_version": price.model_version,
                    "clean_per_100": str(price.clean_per_100),
                }
            else:
                quote_contract = (
                    ContractReviewPacket.model_validate_json(read_evidence_json(args.contract))
                    if args.contract is not None
                    else None
                )
                result = asdict(asyncio.run(_publish(packet, quote_contract)))
    except (BondRefused, SchemaAdmissionError) as exc:
        print(json.dumps({"status": "refused", "reason": exc.reason}), file=sys.stderr)
        return 2
    except OSError, ValueError, SQLAlchemyError, RecursionError:
        print(
            json.dumps({"status": "refused", "reason": "invalid_input_or_authority"}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, sort_keys=True))
    return 2 if result.get("refusal") is not None or result.get("held") is True else 0


if __name__ == "__main__":
    raise SystemExit(main())
