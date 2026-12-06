"""Inspect action coverage and renewal deadlines through the private operator connection."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.connection import database_connect_args
from app.models.corporate_action import StockActionState
from app.models.stock_catalog import (
    StockCatalogAdmission,
    StockCatalogGeneration,
    StockCatalogListing,
)
from app.models.stock_catalog_finance import StockCatalogActionCoverage, StockCatalogInstrument
from app.services.dividend_source_evidence import featured_dividend_evidence
from app.services.stock_admission import ProductAdmission, evaluate_admission
from app.services.stock_catalog_actions import load_catalog_action_authority
from app.services.stock_catalog_publish import CatalogPublishError
from app.services.stock_quote_rules import CURATED_SYMBOLS, verified_mapping
from app.services.stock_quotes import load_stock_catalog
from app.tasks.stock_actions import _catalog_proof_key, _clock, _featured_proof_key
from app.tasks.stock_catalog_import import _canonical_id, _check_connection, _database_settings
from app.tasks.stock_scheduler import _admissions

_LOCAL_TIMEOUT = 30
_MAX_PAGE = 20
_REVIEW_LEAD_HOURS = 6
_ATTEMPT_REASONS = frozenset(
    {
        "account_budget",
        "admission",
        "admission_changed",
        "attempt_budget",
        "attempt_timeout",
        "byte_budget",
        "content_encoding",
        "content_type",
        "coverage_policy",
        "cursor_conflict",
        "cursor_loop",
        "cursor_order",
        "cycle_budget",
        "duplicate_identity",
        "frame_limit",
        "historical_until_close",
        "http_retry_exhausted",
        "http_status",
        "identity_or_known_id_gap",
        "invalid_body",
        "invalid_currency",
        "invalid_cursor",
        "invalid_date",
        "invalid_envelope",
        "invalid_frame",
        "invalid_framing",
        "invalid_identity",
        "invalid_json",
        "invalid_rate",
        "invalid_record",
        "invalid_subtype",
        "invalid_symbol",
        "invalid_timestamp",
        "journal_baseline",
        "known_cursor_mismatch",
        "known_id_budget",
        "known_id_stalled",
        "known_membership_changed",
        "known_page_limit",
        "lease",
        "mapping",
        "missing_or_uncertain",
        "mutation_budget",
        "outside_window",
        "page_budget",
        "page_token_rejected",
        "provider_quota",
        "publication_changed",
        "record_limit",
        "replay_timeout",
        "replay_unavailable",
        "response_depth",
        "response_limit",
        "rest_stalled",
        "retry_after",
        "source_gap",
        "transport",
        "truncated_frame",
        "unexpected_identity",
        "unknown_schema",
        "unreviewed_window",
        "validated",
        "verified",
    }
)


class _StatusSettings(BaseSettings):
    """Only the scheduler controls that affect action dispatch or its proof."""

    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    env: Literal["dev", "test", "prod"] = "prod"
    stock_data_account: str = Field(default="birja", min_length=1, max_length=128)
    stock_data_server: str = Field(default="birja", min_length=1, max_length=128)
    stock_actions_enabled: bool = False
    stock_actions_coverage_start: datetime | Literal[""] | None = None
    stock_actions_poll_interval_seconds: int = Field(default=60, ge=60, le=120)
    stock_actions_health_max_age_seconds: int = Field(default=120, ge=1, le=120)
    stock_actions_future_days: Literal[90] = 90
    stock_actions_segment_days: int = Field(default=31, ge=1, le=366)

    @property
    def scope(self) -> dict[str, str]:
        return {"account": self.stock_data_account, "server": self.stock_data_server}


def _utc_stamp(value: object) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment.astimezone(UTC) if moment.utcoffset() == timedelta(0) else None


def _stamp(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


@dataclass(frozen=True)
class _Authority:
    limiting: str
    valid_until: datetime | None = None
    status: Literal["current", "expired", "missing", "denied"] = "current"

    def report(self, now: datetime, lead: timedelta) -> dict[str, object]:
        expiring = (
            self.status == "current"
            and self.valid_until is not None
            and self.valid_until <= now + lead
        )
        return {
            "status": "expiring" if expiring else self.status,
            "limiting": self.limiting,
            "valid_until": _stamp(self.valid_until),
        }


def _earliest(options: Sequence[_Authority]) -> _Authority:
    blocked = [authority for authority in options if authority.status != "current"]
    return min(
        blocked or options,
        key=lambda authority: authority.valid_until or datetime.max.replace(tzinfo=UTC),
    )


def _deadline(kind: str, end: datetime, at: datetime) -> _Authority:
    return _Authority(kind, end, "expired" if end <= at else "current")


def _product(
    item: ProductAdmission | None, product: str, at: datetime, scope: dict[str, str]
) -> _Authority:
    if item is None:
        return _Authority(product, status="missing")
    if item.state != "approved" or any(
        item.scope.get(key) != value for key, value in scope.items()
    ):
        return _Authority(product, status="denied")
    dates = [item.valid_until] if item.valid_until is not None else []
    if product == "calendar":
        review_end = _utc_stamp(item.calendar.get("review_valid_until"))
        if review_end is not None:
            dates.append(review_end)
    if dates and min(dates) <= at:
        return _Authority(product, min(dates), "expired")
    capabilities = ("rest", "replay") if product == "actions" else (None,)
    decisions = [
        evaluate_admission(
            item,
            product,
            purpose,
            at,
            account=scope["account"],
            server=scope["server"],
            feed="alpaca-corporate-actions" if product == "actions" else "iex",
            capability=capability,
        )
        for purpose in ("collection", "derived", "retention")
        for capability in capabilities
    ]
    expiry = [
        decision.valid_until for decision in decisions if decision.allowed and decision.valid_until
    ]
    if len(expiry) != len(decisions):
        return _Authority(product, status="denied")
    return _Authority(product, min(expiry))


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < 2**63 else None


def _completed(value: object, now: datetime) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    start, end, checked = (_utc_stamp(value.get(key)) for key in ("start", "end", "checked_at"))
    count = _count(value.get("observations"))
    if (
        start is None
        or end is None
        or checked is None
        or not start <= end <= checked <= now
        or count is None
        or value.get("quiet") is not (count == 0)
    ):
        return None
    return {
        "status": "quiet" if count == 0 else "observed",
        "covered_from": start.isoformat(),
        "covered_through": end.isoformat(),
        "checked_at": checked.isoformat(),
        "observations": count,
    }


def _attempt(value: object, now: datetime) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    started, progress, checked = (
        _utc_stamp(value.get(key)) for key in ("started_at", "progress_at", "checked_at")
    )
    if (
        started is None
        or checked is None
        or not started <= checked <= now
        or (progress is not None and not started <= progress <= checked)
    ):
        return None
    outcome, reason = value.get("outcome"), value.get("reason")
    return {
        "started_at": started.isoformat(),
        "checked_at": checked.isoformat(),
        "progress_at": _stamp(progress),
        "progress_age_seconds": int((now - progress).total_seconds()) if progress else None,
        "status": outcome
        if outcome in ("complete", "progress", "pending", "stalled")
        else "unknown",
        "reason": reason if isinstance(reason, str) and reason in _ATTEMPT_REASONS else "unknown",
        "attempts": _count(value.get("attempts")),
        "observations": _count(value.get("observations")),
    }


def _instrument(
    coin_id: int,
    state: StockActionState | None,
    authority: _Authority,
    settings: _StatusSettings,
    now: datetime,
    lead: timedelta,
    *,
    proof: str | None,
    calendar_generation: int | None,
    generation: int | None,
    catalog: StockCatalogActionCoverage | None = None,
    cohort: Literal["featured", "catalog"],
) -> dict[str, Any]:
    stage = state.staged_continuation or {} if state is not None else {}
    saved = stage.get("last_completed")
    marker = saved if isinstance(saved, dict) else {}
    complete = _completed(marker, now)
    attempt = _attempt(stage.get("last_attempt"), now)
    ready = authority.status == "current" and proof is not None
    lease_until = state.valid_until if state is not None else None
    end = _utc_stamp(marker.get("end")) if complete is not None else None
    fresh_until = (
        end + timedelta(seconds=settings.stock_actions_health_max_age_seconds)
        if end is not None
        else None
    )
    if complete is None:
        coverage = "missing"
    elif (
        ready
        and state is not None
        and state.health == "current"
        and state.admission_generation == generation
        and stage.get("state_epoch") == state.epoch
        and marker.get("calendar_generation") == calendar_generation
        and (state.coverage_start, state.covered_until) == (_utc_stamp(marker["start"]), end)
        and _utc_stamp(marker["checked_at"]) == state.checked_at
        and (state.next_blocking_at is None or now < state.next_blocking_at)
        and lease_until is not None
        and now < lease_until
        and fresh_until is not None
        and now < fresh_until
        and (
            stage.get("policy_key") == marker.get("policy_key") == proof
            if cohort == "featured"
            else catalog is not None
            and stage.get("completed_policy") == proof
            and (
                catalog.admission_id,
                catalog.coverage_start,
                catalog.covered_until,
                catalog.observed_at,
                catalog.valid_until,
            )
            == (
                generation,
                state.coverage_start,
                state.covered_until,
                state.checked_at,
                lease_until,
            )
        )
    ):
        coverage = "current"
    else:
        coverage = "stale"

    activity = "no_attempt"
    if attempt is not None:
        activity = attempt["status"]
        stalled_after = max(
            settings.stock_actions_poll_interval_seconds,
            settings.stock_actions_health_max_age_seconds,
        )
        advanced = datetime.fromisoformat(attempt["progress_at"] or attempt["started_at"])
        if now - advanced >= timedelta(seconds=stalled_after) and (
            activity != "complete" or coverage != "current"
        ):
            activity = "stalled"
    return {
        "coin_id": coin_id,
        "authority": authority.report(now, lead),
        "dispatch": "disabled"
        if not settings.stock_actions_enabled
        else "ready"
        if ready
        else "blocked",
        "coverage": coverage,
        "fresh_until": _stamp(fresh_until),
        "lease_until": _stamp(lease_until),
        "activity": activity,
        "last_completed": complete,
        "last_attempt": attempt,
    }


async def _featured(
    db: AsyncSession,
    settings: _StatusSettings,
    now: datetime,
    lead: timedelta,
    admissions: dict[str, ProductAdmission],
) -> list[dict[str, Any]]:
    mappings = await load_stock_catalog(db)
    products = [
        _product(admissions.get(product), product, now, settings.scope)
        for product in ("actions", "reference", "calendar")
    ]
    baseline = settings.stock_actions_coverage_start
    mapping_ok = (
        len(mappings) == len(CURATED_SYMBOLS)
        and {mapping.symbol for mapping in mappings} == CURATED_SYMBOLS
        and len({mapping.provider_asset_id for mapping in mappings}) == len(mappings)
        and all(verified_mapping(mapping, now) for mapping in mappings)
    )
    if not mapping_ok:
        products.append(_Authority("mapping", status="denied"))
    if not isinstance(baseline, datetime) or baseline.tzinfo != UTC or baseline > now:
        products.append(_Authority("coverage_policy", status="denied"))
        baseline = None
    authority = _earliest(products)
    actions, calendar = admissions.get("actions"), admissions.get("calendar")
    reviewed = (
        featured_dividend_evidence(actions, at=now, **settings.scope)
        if actions is not None and authority.status == "current"
        else ()
    )
    proof = (
        _featured_proof_key(
            admissions,
            mappings,
            {
                "account": settings.stock_data_account,
                "server": settings.stock_data_server,
            },
            baseline,
            settings.stock_actions_segment_days,
        )
        if baseline is not None and authority.status == "current"
        else None
    )
    states = {
        state.coin_id: state
        for state in (
            await db.scalars(
                select(StockActionState).where(
                    StockActionState.coin_id.in_([m.coin_id for m in mappings])
                )
            )
        ).all()
    }
    return [
        _instrument(
            mapping.coin_id,
            states.get(mapping.coin_id),
            _earliest(
                [
                    authority,
                    *(
                        _deadline("dividend_review", item.valid_until, now)
                        for item in reviewed
                        if item.symbol == mapping.symbol
                    ),
                ]
            ),
            settings,
            now,
            lead,
            proof=proof,
            calendar_generation=calendar.generation if calendar else None,
            generation=actions.generation if actions else None,
            cohort="featured",
        )
        for mapping in sorted(mappings, key=lambda item: item.coin_id)
    ]


async def _catalog(
    db: AsyncSession,
    settings: _StatusSettings,
    now: datetime,
    lead: timedelta,
    calendar: _Authority,
    *,
    after: int,
    limit: int,
    coin_id: int | None,
) -> tuple[list[dict[str, Any]], int | None]:
    binding, listing, generation = (
        StockCatalogInstrument,
        StockCatalogListing,
        StockCatalogGeneration,
    )
    page = (
        select(binding.coin_id, listing, generation, StockActionState, StockCatalogActionCoverage)
        .join(
            listing,
            (listing.id == binding.listing_id) & (listing.security_id == binding.catalog_id),
        )
        .join(generation, generation.id == listing.generation_id)
        .outerjoin(StockActionState, StockActionState.coin_id == binding.coin_id)
        .outerjoin(
            StockCatalogActionCoverage, StockCatalogActionCoverage.coin_id == binding.coin_id
        )
        .where(binding.coin_id > after)
        .order_by(binding.coin_id)
        .limit(limit + 1)
    )
    if coin_id is not None:
        page = page.where(binding.coin_id == coin_id)
    if settings.env != "test":
        page = page.where(generation.mode == "live")
    rows = (await db.execute(page)).all()
    result = []
    for instrument, issue, source, state, coverage in rows[:limit]:
        authority = await load_catalog_action_authority(
            db, instrument, now, allow_fixture=settings.env == "test", **settings.scope
        )
        grant = StockCatalogAdmission
        exact = select(grant.valid_until, grant.revoked_at).where(
            grant.artifact == "catalog_actions",
            grant.is_fixture == (source.mode == "fixture"),
            grant.reviewed_at <= now,
            grant.scope.contains(
                {
                    **settings.scope,
                    "feed": "alpaca-corporate-actions",
                    "catalog_id": str(issue.security_id),
                    "listing_id": str(issue.id),
                    "provider_asset_id": issue.provider_asset_id,
                }
            ),
        )
        if authority is not None:
            exact = exact.where(grant.id == authority.admission_id)
        else:
            exact = exact.order_by(grant.reviewed_at.desc(), grant.id.desc()).limit(1)
        matched = (await db.execute(exact)).one_or_none()
        grant_status = (
            _Authority("actions", status="missing")
            if matched is None
            else _Authority("actions", status="denied")
            if matched.revoked_at is not None
            else _deadline("actions", matched.valid_until, now)
        )
        deadlines = [
            grant_status,
            calendar,
            _deadline("listing", min(issue.valid_until, source.valid_until), now),
        ]
        if issue.provider_valid_until is not None:
            deadlines.append(_deadline("binding", issue.provider_valid_until, now))
        proof = None
        if authority is not None:
            deadlines.extend(
                _deadline("alias", alias.valid_until, now) for alias in authority.aliases
            )
            deadlines.extend(
                _deadline("dividend_review", item.valid_until, now)
                for item in authority.dividend_evidence
            )
            if authority.binding.identity_valid_until is not None:
                deadlines.append(_deadline("binding", authority.binding.identity_valid_until, now))
            if authority.policy is not None:
                proof = _catalog_proof_key(
                    authority,
                    settings.stock_actions_future_days,
                    settings.stock_actions_segment_days,
                )
        effective = _earliest(deadlines)
        if effective.status == "current" and proof is None:
            effective = _Authority(
                "actions" if authority is not None else "binding", status="denied"
            )
        result.append(
            _instrument(
                instrument,
                state,
                effective,
                settings,
                now,
                lead,
                proof=proof,
                calendar_generation=authority.calendar.generation if authority else None,
                generation=authority.admission_id if authority else None,
                catalog=coverage,
                cohort="catalog",
            )
        )
    return result, rows[limit - 1][0] if len(rows) > limit else None


async def _read_only(db: AsyncSession) -> None:
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))


async def _inspect(
    db: AsyncSession,
    settings: _StatusSettings,
    *,
    now: datetime,
    cohort: Literal["featured", "catalog"],
    after: int = 0,
    limit: int = _MAX_PAGE,
    lead_hours: int = _REVIEW_LEAD_HOURS,
    coin_id: int | None = None,
) -> dict[str, Any]:
    admissions = await _admissions(db)
    lead = timedelta(hours=lead_hours)
    if cohort == "featured":
        instruments = await _featured(db, settings, now, lead, admissions)
        next_after = None
    else:
        instruments, next_after = await _catalog(
            db,
            settings,
            now,
            lead,
            _product(admissions.get("calendar"), "calendar", now, settings.scope),
            after=after,
            limit=limit,
            coin_id=coin_id,
        )
    return {
        "cohort": cohort,
        "checked_at": now.isoformat(),
        "next_after": next_after,
        "instruments": instruments,
        "attention": not instruments
        or any(
            row["authority"]["status"] != "current"
            or row["dispatch"] != "ready"
            or row["coverage"] != "current"
            or row["activity"] in ("pending", "stalled", "unknown")
            for row in instruments
        ),
    }


def _args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("featured", "catalog"))
    parser.add_argument("--review-lead-hours", type=int, default=_REVIEW_LEAD_HOURS)
    selected = parser.add_mutually_exclusive_group()
    selected.add_argument("--after", type=_canonical_id)
    selected.add_argument("--coin-id", type=_canonical_id)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args(argv)
    if not 1 <= args.review_lead_hours <= 48:
        parser.error("Review lead must be between 1 and 48 hours")
    if args.cohort == "featured" and any(
        value is not None for value in (args.after, args.coin_id, args.limit)
    ):
        parser.error("Catalog selection options require the catalog cohort")
    if args.limit is not None and not 1 <= args.limit <= _MAX_PAGE:
        parser.error("Page size must be between 1 and 20")
    return args


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    connection = _database_settings(False)
    settings = _StatusSettings(env=connection.env)
    engine = create_async_engine(
        connection.database_url,
        connect_args=database_connect_args(connection),
        hide_parameters=True,
    )
    try:
        async with asyncio.timeout(_LOCAL_TIMEOUT), AsyncSession(engine) as db, db.begin():
            await _read_only(db)
            await _check_connection(await db.connection(), False, for_finance=True)
            return await _inspect(
                db,
                settings,
                now=await _clock(db),
                cohort=args.cohort,
                after=args.after or 0,
                limit=args.limit or _MAX_PAGE,
                lead_hours=args.review_lead_hours,
                coin_id=args.coin_id,
            )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = _args(argv)
    try:
        result = asyncio.run(_run(args))
    except CatalogPublishError, ValueError, OSError, SQLAlchemyError, TimeoutError:
        print(
            json.dumps({"disposition": "refused", "reason": "action_status_refused"}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
