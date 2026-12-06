"""Review or publish one normalized current bond input under migrator authority."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.connection import database_connect_args
from app.db.portfolio_migrate import require_migrator, require_source
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.bond import BondInputVersion, BondIssue
from app.models.price import Coin
from app.services.bond_authority import (
    BondInputPacket,
    RegisteredBond,
    evaluate_bond_input,
    lock_bond_issue,
    registered_bond,
)
from app.services.bond_qualification import BondPrice, BondRefused
from app.tasks.bond_qualification import read_evidence_json


@dataclass(frozen=True, slots=True)
class BondPublication:
    issue_key: str
    version_id: int
    digest: str
    changed: bool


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


async def publish_bond_input(
    db: AsyncSession,
    packet: BondInputPacket,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> BondPublication:
    """Persist one current packet in the caller's authenticated transaction."""
    conn = await db.connection()
    await require_migrator(conn)
    await require_schema(conn, consumer="bond")
    registered = registered_bond(packet)
    await lock_bond_issue(db, packet.issue_key)
    as_of = clock()
    price = review_bond_input(packet, as_of)
    issue = await _issue(db, packet.issue_key, registered)
    digest = packet.digest()
    if issue.active_input_version_id is not None:
        active = await db.get(BondInputVersion, issue.active_input_version_id)
        if active is None or active.issue_id != issue.id:
            raise BondRefused("active_version_mismatch")
        if active.digest == digest:
            return BondPublication(issue.issue_key, active.id, digest, False)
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
    return BondPublication(issue.issue_key, version.id, digest, True)


async def _publish(packet: BondInputPacket) -> BondPublication:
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
            return await publish_bond_input(db, packet)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("review", "publish"))
    parser.add_argument("packet", type=Path, help="One reviewed normalized issue packet")
    args = parser.parse_args(argv)
    try:
        packet = BondInputPacket.model_validate_json(read_evidence_json(args.packet))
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
            result = asdict(asyncio.run(_publish(packet)))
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
