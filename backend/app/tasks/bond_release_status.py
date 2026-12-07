"""Verify bond release evidence without publishing, trading or posting payments."""

import argparse
import asyncio
import json
import logging
import os
import stat
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from app.core.config import SchedulerSettings, get_scheduler_settings, get_settings
from app.db.connection import DatabaseSettings, database_connect_args
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.services.bond_authority import (
    NEW_YORK,
    REGISTERED_BONDS,
    BondInputPacket,
    evaluate_bond_input,
    registered_bond,
)
from app.services.bond_markets import (
    BondOrderSession,
    bond_order_session,
    load_bond_market_state,
)
from app.services.bond_payment_rules import (
    ContractReviewPacket,
    derive_contract_schedule,
    schedule_fingerprint,
)
from app.services.bond_qualification import BondRefused, Cohort, Qualification
from app.tasks.bond_payments import BondPaymentProgress
from app.tasks.bond_qualification import read_evidence_json

_REQUIRED_ISSUES = tuple(REGISTERED_BONDS)
_CHECK_TIMEOUT_SECONDS = 12
BOND_CYCLE_MARKER = Path("/tmp/birja-bond-settlement-cycle.json")  # noqa: S108 - container-local
_MARKER_MAX_BYTES = 4096
_MARKER_MAX_AGE = timedelta(seconds=150)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BondIssueStatus:
    issue_key: str
    category: Cohort
    status: Literal["ready", "refused"] = "refused"
    reason: str = "issue_not_admitted"
    version_id: int | None = None
    input_digest: str | None = None
    contract_review_id: int | None = None
    contract_digest: str | None = None
    observed_on: date | None = None
    valuation_date: date | None = None
    model_version: str | None = None
    clean_per_100: str | None = None
    next_open_at: datetime | None = None
    expires_at: datetime | None = None


class BondCycleMarker(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1] = 1
    process: str
    completed_at: AwareDatetime
    capture_enabled: bool
    progress: BondPaymentProgress


def _digest(payload: dict[str, object]) -> str:
    return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _session_status(
    result: BondIssueStatus,
    packet: BondInputPacket,
    qualification: Qualification,
    session: BondOrderSession,
    contract_until: datetime,
) -> BondIssueStatus:
    result = replace(result, next_open_at=session.next_open_at)
    evidence, price = qualification.evidence, qualification.price
    if evidence is None or price is None:
        # A visible dated mark does not authorize another order.
        return replace(result, reason=qualification.reason)

    covered_through = min(packet.order_calendar.coverage_end, packet.issue.policy.coverage_end)
    expiries = [evidence.expires_at, contract_until, packet.order_calendar.valid_until]
    if covered_through < date.max:
        expiries.append(datetime.combine(covered_through + timedelta(days=1), time.min, NEW_YORK))
    result = replace(
        result,
        valuation_date=price.valuation_date,
        model_version=price.model_version,
        clean_per_100=str(price.clean_per_100),
        expires_at=min(expiries).astimezone(UTC),
    )
    if session.state == "open":
        return replace(result, status="ready", reason="open")
    next_open = session.next_open_at
    if next_open is None:
        return replace(result, reason="order_calendar_unavailable")
    if next_open >= contract_until:
        return replace(result, reason="contract_review_expired_before_open")
    if bond_order_session(packet.order_calendar, next_open).state != "open":
        return replace(result, reason="order_calendar_unavailable")
    next_qualification = evaluate_bond_input(packet, next_open)
    if not next_qualification.allowed:
        return replace(result, reason=f"{next_qualification.reason}_before_open")
    return replace(result, status="ready", reason="market_closed")


def check_packet(
    issue_key: str,
    packet: BondInputPacket,
    contract: ContractReviewPacket,
    *,
    as_of: datetime,
) -> BondIssueStatus:
    """Assess one reviewed pair at the current clock and its next order opening."""
    result = BondIssueStatus(issue_key, REGISTERED_BONDS[issue_key].category)
    try:
        registered = registered_bond(packet)
        if (
            packet.issue_key != issue_key
            or contract.issue_key != issue_key
            or (contract.terms.identifier, contract.terms.cohort)
            != (registered.identifier, registered.category)
        ):
            raise BondRefused("contract_packet_mismatch")
        schedule = derive_contract_schedule(contract, as_of=as_of)
        if schedule.hold_reason is not None:
            raise BondRefused(schedule.hold_reason)
        if registered.category == "corporate" and not contract.terms.review.high_grade:
            raise BondRefused("terms_unsupported")
        if schedule.fingerprint != schedule_fingerprint(packet.issue.terms):
            raise BondRefused("contract_terms_conflict")
    except BondRefused as exc:
        return replace(result, reason=exc.reason)
    result = replace(
        result,
        input_digest=packet.digest(),
        contract_digest=_digest(contract.model_dump(mode="json")),
        observed_on=packet.issue.observation.observed_on,
    )
    return _session_status(
        result,
        packet,
        evaluate_bond_input(packet, as_of),
        bond_order_session(packet.order_calendar, as_of),
        contract.terms.review.valid_until,
    )


async def check_admitted(db: AsyncSession, *, as_of: datetime) -> list[BondIssueStatus]:
    """Inspect both registered issues within a caller's read-only database snapshot."""
    results = []
    for issue_key in _REQUIRED_ISSUES:
        result = BondIssueStatus(issue_key, REGISTERED_BONDS[issue_key].category)
        state = await load_bond_market_state(db, issue_key, as_of=as_of)
        if state is None:
            results.append(result)
            continue
        packet, version, review = state.packet, state.version, state.contract_review
        if not state.qualification.allowed or packet is None or version is None or review is None:
            reason = (
                state.qualification.reason
                if not state.qualification.allowed
                else ("contract_review_unavailable")
            )
            results.append(replace(result, reason=reason))
            continue
        result = replace(
            result,
            version_id=version.id,
            input_digest=version.digest,
            contract_review_id=review.id,
            contract_digest=_digest(review.payload),
            observed_on=version.observed_on,
        )
        try:
            contract = ContractReviewPacket.model_validate_json(json.dumps(review.payload))
            schedule = derive_contract_schedule(contract, as_of=as_of)
            payload = contract.model_dump(mode="json")
            source = {
                "terms_sources": payload["terms_sources"],
                "banking_calendar": payload["banking_calendar"],
            }
            if (
                review.issue_id != state.issue.id
                or review.terms_revision != contract.terms.terms_revision
                or review.schedule_fingerprint != schedule.fingerprint
                or review.source_id != contract.banking_calendar.kind
                or review.source_version != contract.terms.terms_revision
                or review.source_digest != _digest(source)
                or review.evidence != source
                or review.review_scope != contract.review_scope
                or review.verified_at != contract.terms.review.reviewed_at
                or review.valid_until != contract.terms.review.valid_until
                or schedule.hold_reason is not None
            ):
                raise ValueError("Invalid retained review")
        except ValueError:
            results.append(replace(result, reason="contract_review_mismatch"))
            continue
        results.append(
            _session_status(result, packet, state.qualification, state.session, review.valid_until)
        )
    return results


def _runtime_engine(settings: DatabaseSettings, role: str) -> AsyncEngine:
    if settings.env != "prod":
        raise BondRefused("production_settings_required")
    url = make_url(settings.database_url)
    if url.drivername != "postgresql+asyncpg" or url.username != role or url.query:
        raise BondRefused("incompatible_role")
    return create_async_engine(
        settings.database_url, connect_args=database_connect_args(settings), hide_parameters=True
    )


async def _read_admitted_schema(conn: AsyncConnection, role: str) -> str:
    await conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    correct_role, tls = (
        await conn.execute(
            text("""
                SELECT session_user = :role AND current_user = :role AND EXISTS (
                           SELECT 1 FROM pg_catalog.pg_roles
                           WHERE rolname = current_user AND rolcanlogin
                             AND NOT (rolsuper OR rolcreaterole OR rolcreatedb
                                      OR rolreplication OR rolbypassrls)
                       ),
                       EXISTS (SELECT 1 FROM pg_catalog.pg_stat_ssl
                               WHERE pid = pg_backend_pid() AND ssl)
            """),
            {"role": role},
        )
    ).one()
    if not correct_role:
        raise BondRefused("incompatible_role")
    if not tls:
        raise BondRefused("tls_unavailable")
    return await require_schema(conn, consumer="bond_payment")


async def _admitted_command() -> dict[str, object]:
    engine = _runtime_engine(get_settings(), "birja_app")
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_SECONDS), engine.begin() as conn:
            revision = await _read_admitted_schema(conn, "birja_app")
            as_of = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
            async with AsyncSession(conn) as db:
                results = await check_admitted(db, as_of=as_of)
        return _issue_report(results, as_of, revision=revision)
    finally:
        await engine.dispose()


def _process_identity(pid: int) -> str:
    proc = Path("/proc") / str(pid)
    namespace = os.readlink(proc / "ns/pid")
    # Field 22 is the kernel start time. The executable name may contain spaces.
    start = (proc / "stat").read_text().rpartition(") ")[2].split()[19]
    return f"{namespace}/{pid}/{start}"


def record_bond_cycle(settings: SchedulerSettings, progress: BondPaymentProgress) -> None:
    """Keep the most recent completed settlement outcome in this scheduler container."""
    if settings.env != "prod":
        return
    temporary = None
    try:
        marker = BondCycleMarker(
            process=_process_identity(os.getpid()),
            completed_at=datetime.now(UTC),
            capture_enabled=settings.portfolio_daily_capture_enabled,
            progress=progress,
        )
        with tempfile.NamedTemporaryFile(dir=BOND_CYCLE_MARKER.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(marker.model_dump_json().encode())
        temporary.replace(BOND_CYCLE_MARKER)
    except OSError, ValueError, IndexError:
        logger.warning("bond settlement cycle evidence unavailable")
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.warning("bond settlement temporary evidence cleanup failed")


def _read_cycle_marker(
    *, as_of: datetime, capture_enabled: bool
) -> tuple[str, BondCycleMarker | None]:
    try:
        # A scheduler exec shares the PID namespace and service user with PID 1.
        descriptor = os.open(BOND_CYCLE_MARKER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.geteuid()
                or stat.S_IMODE(metadata.st_mode) != 0o600
                or metadata.st_size > _MARKER_MAX_BYTES
            ):
                return "cycle_invalid", None
            marker = BondCycleMarker.model_validate_json(stream.read(_MARKER_MAX_BYTES))
        process = _process_identity(1)
    except FileNotFoundError:
        return "cycle_missing", None
    except OSError, ValueError, IndexError:
        return "cycle_invalid", None
    if marker.process != process:
        return "cycle_runtime_mismatch", None
    if marker.capture_enabled != capture_enabled:
        return "cycle_configuration_mismatch", None
    if not timedelta(0) <= as_of - marker.completed_at < _MARKER_MAX_AGE:
        return "cycle_stale", None
    progress = marker.progress
    if progress.status == "unavailable":
        return "cycle_unavailable", marker
    if progress.status == "source_error" or progress.retried:
        return "cycle_error", marker
    if progress.refused:
        return "cycle_refused", marker
    return "cycle_completed", marker


async def _scheduler_command(*, prestart: bool) -> dict[str, object]:
    settings = get_scheduler_settings()
    engine = _runtime_engine(settings, "birja_scheduler")
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_SECONDS), engine.begin() as conn:
            revision = await _read_admitted_schema(conn, "birja_scheduler")
            due, as_of = (
                await conn.execute(
                    text("""
                        SELECT EXISTS (
                            SELECT 1 FROM public.bond_payment_candidates(NULL, NULL, NULL, 1)
                        ), clock_timestamp()
                    """)
                )
            ).one()
        capture_enabled = settings.portfolio_daily_capture_enabled
        reason, marker = (
            ("prestart_checks_passed", None)
            if prestart
            else _read_cycle_marker(as_of=as_of, capture_enabled=capture_enabled)
        )
        return {
            "status": "ready"
            if reason in {"prestart_checks_passed", "cycle_completed"}
            else ("refused"),
            "reason": reason,
            "revision": revision,
            "checked_at": as_of,
            "mode": "prestart" if prestart else "serving",
            "daily_capture_enabled": capture_enabled,
            "queue": "due" if due else "empty",
            "cycle_completed_at": marker.completed_at if marker else None,
            "cycle": asdict(marker.progress) if marker else None,
        }
    finally:
        await engine.dispose()


def _issue_report(
    results: list[BondIssueStatus], as_of: datetime, *, revision: str | None = None
) -> dict[str, object]:
    ready = all(entry.status == "ready" for entry in results)
    return {
        "status": "ready" if ready else "refused",
        "checked_at": as_of,
        "revision": revision,
        "issues": [asdict(entry) for entry in results],
    }


def _packet_command(args: argparse.Namespace) -> dict[str, object]:
    as_of = datetime.now(UTC)
    results = []
    for issue_key in _REQUIRED_ISSUES:
        category = REGISTERED_BONDS[issue_key].category
        quote = getattr(args, f"{category}_quote")
        contract = getattr(args, f"{category}_contract")
        try:
            if not all(path.is_file() and not path.is_symlink() for path in (quote, contract)):
                raise ValueError("Expected protected regular files")
            result = check_packet(
                issue_key,
                BondInputPacket.model_validate_json(read_evidence_json(quote)),
                ContractReviewPacket.model_validate_json(read_evidence_json(contract)),
                as_of=as_of,
            )
        except OSError, ValueError, RecursionError:
            result = BondIssueStatus(issue_key, category, reason="invalid_review_packet")
        results.append(result)
    return _issue_report(results, as_of)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    packets = commands.add_parser("check-packets", help="Check both normalized packet pairs")
    for category in ("treasury", "corporate"):
        packets.add_argument(f"--{category}-quote", type=Path, required=True)
        packets.add_argument(f"--{category}-contract", type=Path, required=True)
    commands.add_parser("check-admitted", help="Check installed inputs using the app role")
    scheduler = commands.add_parser("check-scheduler", help="Check the restricted bond scheduler")
    scheduler.add_argument(
        "--prestart",
        action="store_true",
        help="Verify staged authority before the scheduler starts",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "check-packets":
            result = _packet_command(args)
        elif args.command == "check-admitted":
            result = asyncio.run(_admitted_command())
        else:
            result = asyncio.run(_scheduler_command(prestart=args.prestart))
    except (BondRefused, SchemaAdmissionError) as exc:
        result = {"status": "refused", "reason": exc.reason}
    except OSError, ValueError, SQLAlchemyError, TimeoutError:
        result = {"status": "refused", "reason": "unavailable"}
    print(json.dumps(result, default=str, sort_keys=True))
    return int(result["status"] != "ready")


if __name__ == "__main__":
    raise SystemExit(main())
