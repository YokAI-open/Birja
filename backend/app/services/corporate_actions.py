"""Immutable corporate-action accounting in caller-owned transactions.

Use one READ COMMITTED transaction per instrument; any raised exception requires
rollback of the whole business operation. Provider I/O is forbidden here. Batch
completeness supplies observations, never monitoring authority or permission.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal, cast
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    and_,
    case,
    exists,
    func,
    literal,
    or_,
    select,
    text,
    true,
    update,
)
from sqlalchemy import (
    cast as sql_cast,
)
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.corporate_action import (
    StockActionEvent,
    StockActionObservation,
    StockActionResolution,
    StockActionRevision,
    StockActionSource,
    StockActionState,
    StockDividendEntitlement,
    StockOwnershipMovement,
    StockSplitApplication,
)
from app.models.price import Coin
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog_finance import StockCatalogActionCoverage
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.services.alpaca_actions import ActionBatch
from app.services.corporate_action_rules import (
    CutoffEvidence,
    NormalizedAction,
    SplitOwner,
    classify_action,
    dividend_cutoff,
    plan_forward_split,
)
from app.services.dividend_source_evidence import ReviewedDividend, featured_dividend_evidence
from app.services.stock_admission import ProductAdmission, evaluate_admission
from app.services.stock_ownership import (
    OwnershipHeld,
    StockMovementInput,
    acquire_stock_gate,
    append_stock_movement,
    assert_ownership_consistent,
    assert_stock_terminal_clock,
    ownership_digest,
    portfolio_digest_rows,
    reconstruct_stock_quantity,
)
from app.services.stock_quote_rules import StockMapping, utc, verified_mapping
from app.services.stock_quotes import load_stock_catalog
from app.services.stock_sessions import EXCHANGES, build_sessions

if TYPE_CHECKING:
    from app.services.stock_catalog_actions import CatalogActionAuthority


class ActionHeld(ValueError):
    """Fixed safe refusal; never provider text."""


@dataclass(frozen=True)
class PersistedAction:
    event_id: int
    revision_id: int
    classification: str
    reason: str


async def _clock(db: AsyncSession) -> datetime:
    return cast(datetime, (await db.execute(select(func.clock_timestamp()))).scalar_one())


async def _action_gate(
    db: AsyncSession, coin_id: int, catalog: CatalogActionAuthority | None
) -> None:
    if catalog is not None:
        from app.services.stock_catalog_actions import lock_catalog_action_scope

        if catalog.binding.coin_id != coin_id:
            raise ActionHeld("identity_conflict")
        await lock_catalog_action_scope(db)
    await acquire_stock_gate(db, coin_id)


async def _check_catalog_action(
    db: AsyncSession,
    catalog: CatalogActionAuthority,
    *,
    state: StockActionState | None = None,
) -> bool:
    from app.services.stock_catalog_actions import load_catalog_action_authority

    binding = catalog.binding
    now = await _clock(db)
    current = await load_catalog_action_authority(
        db,
        binding.coin_id,
        now,
        account=binding.account,
        server=binding.server,
        allow_fixture=catalog.is_fixture,
    )
    if current != catalog:
        raise ActionHeld("admission_changed")
    if state is None:
        return True
    coverage = await db.get(StockCatalogActionCoverage, binding.coin_id, populate_existing=True)
    return (
        coverage is not None
        and (coverage.catalog_id, coverage.listing_id, coverage.admission_id)
        == (binding.catalog_id, binding.listing_id, catalog.admission_id)
        and state.admission_generation == catalog.admission_id
        and state.health == "current"
        and state.valid_until is not None
        and now < state.valid_until <= catalog.valid_until
        and coverage.coverage_start is not None
        and coverage.covered_until is not None
        and coverage.coverage_start <= coverage.journal_origin <= coverage.covered_until <= now
        and coverage.journal_origin == state.journal_start_at
        and (
            coverage.coverage_start,
            coverage.covered_until,
            coverage.cursor,
            coverage.observed_at,
            coverage.valid_until,
        )
        == (
            state.coverage_start,
            state.covered_until,
            state.cursor,
            state.checked_at,
            state.valid_until,
        )
    )


def _same_catalog_terms(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Re-observation after rename compares economics under the same issue."""
    incidental = {"symbol", "listing_id", "catalog_admission_id", "ingest_hold"}
    return {k: v for k, v in before.items() if k not in incidental} == {
        k: v for k, v in after.items() if k not in incidental
    }


def _current_catalog_revision(
    revision: StockActionRevision, catalog: CatalogActionAuthority
) -> bool:
    terms = revision.normalized_terms
    binding = catalog.binding
    return (
        revision.admission_generation == catalog.admission_id
        and terms.get("catalog_id") == str(binding.catalog_id)
        and str(terms.get("coin_id")) == str(binding.coin_id)
        and terms.get("listing_id") == str(binding.listing_id)
        and terms.get("provider_asset_id") == binding.provider_asset_id
        and terms.get("symbol") == catalog.ticker
    )


_REVIEWED_TERMS = (
    "process_date",
    "ex_date",
    "record_date",
    "payable_date",
    "rate",
    "currency",
    "subtype",
    "foreign",
    "special",
    "due_bills",
)


def _review_of_dividend(
    action: NormalizedAction,
    provider_id: str,
    at: datetime,
    *,
    evidence: ProductAdmission | None,
    mapping: StockMapping | None,
    catalog: CatalogActionAuthority | None,
    account: str,
    server: str,
) -> ReviewedDividend | None:
    issue: tuple[str | None, str, str | None, str | None]
    if catalog is not None:
        from app.services.stock_catalog_actions import matches_catalog_action_symbol

        binding = catalog.binding
        issue = (
            binding.provider_asset_id,
            EXCHANGES.get(binding.listing_exchange, ""),
            str(binding.catalog_id),
            str(binding.listing_id),
        )
        reviews = tuple(
            item
            for item in catalog.dividend_evidence
            if matches_catalog_action_symbol(
                catalog,
                item.symbol,
                action.process_date,
                at,
                corroborated=bool(item.cusip or item.isin),
            )
        )
    elif evidence is not None and mapping is not None and verified_mapping(mapping, at):
        issue = (mapping.provider_asset_id, EXCHANGES.get(mapping.listing_exchange, ""), None, None)
        reviews = tuple(
            item
            for item in featured_dividend_evidence(evidence, at=at, account=account, server=server)
            if item.symbol == mapping.symbol
        )
    else:
        return None
    return next(
        (
            item
            for item in reviews
            if item.provider_event_id == provider_id
            and item.matches_listing(*issue)
            and at < item.valid_until
            and all(getattr(item, field) == getattr(action, field) for field in _REVIEWED_TERMS)
        ),
        None,
    )


def _same_dividend_economics(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Keep the original issue, listing and recorded terms when only evidence is renewed."""
    excluded = {"catalog_admission_id", "ingest_hold", "rate"}
    return Decimal(before["rate"]) == Decimal(after["rate"]) and {
        key: value
        for key, value in before.items()
        if key not in excluded and not key.startswith("dividend_evidence_")
    } == {
        key: value
        for key, value in after.items()
        if key not in excluded and not key.startswith("dividend_evidence_")
    }


def _sweep_key(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


async def _load_admission(db: AsyncSession, product: str) -> ProductAdmission | None:
    columns = [c for c in StockDataAdmission.__table__.columns if c.name != "id"]
    row = (
        (await db.execute(select(*columns).where(StockDataAdmission.product == product)))
        .mappings()
        .one_or_none()
    )
    return ProductAdmission(**row) if row else None


async def _authority(
    db: AsyncSession,
    expected: ProductAdmission | None = None,
    *,
    capability: str = "rest",
    account: str = "birja",
    server: str = "birja",
) -> ProductAdmission:
    evidence = await _load_admission(db, "actions")
    now = await _clock(db)
    if (
        evidence is None
        or (expected is not None and evidence != expected)
        or not all(
            evaluate_admission(
                evidence,
                "actions",
                purpose,
                now,
                feed="alpaca-corporate-actions",
                capability=capability,
                account=account,
                server=server,
            ).allowed
            for purpose in ("collection", "derived", "retention")
        )
    ):
        raise ActionHeld("admission")
    return evidence


async def _guard(
    db: AsyncSession,
    cid: int,
    evidence: ProductAdmission,
    mapping: StockMapping,
    calendar: ProductAdmission | None = None,
    *,
    require_monitor: bool = False,
    expected_units: int | None = None,
    expected_epoch: int | None = None,
    expected_monitor: StockActionState | None = None,
) -> None:
    """Final SQL statement snapshots ALL permission fields and current DB time.

    Unlike SELECT FOR SHARE this requires no runtime UPDATE on admission. Failure
    aborts the caller's whole operation, including prior flushed journal effects.
    A later revocation prevents subsequent API disclosure/fills by generation.
    """
    permission = exists(
        select(StockDataAdmission.id).where(
            *(getattr(StockDataAdmission, k) == v for k, v in asdict(evidence).items()),
            StockDataAdmission.valid_from <= func.clock_timestamp(),
            StockDataAdmission.valid_until > func.clock_timestamp(),
        )
    )
    identity = exists(
        select(StockInstrument.coin_id)
        .join(Coin, Coin.id == StockInstrument.coin_id)
        .where(
            StockInstrument.coin_id == mapping.coin_id,
            StockInstrument.provider_asset_id == mapping.provider_asset_id,
            StockInstrument.provider_verified_at == mapping.provider_verified_at,
            StockInstrument.listing_exchange == mapping.listing_exchange,
            Coin.symbol == mapping.symbol,
            Coin.asset_class == "stock",
            Coin.is_active,
        )
    )
    calendar_permission = (
        exists(
            select(StockDataAdmission.id).where(
                *(getattr(StockDataAdmission, k) == v for k, v in asdict(calendar).items()),
                StockDataAdmission.valid_until > func.clock_timestamp(),
                func.clock_timestamp()
                < datetime.fromisoformat(calendar.calendar["review_valid_until"]),
            )
        )
        if calendar is not None
        else true()
    )
    monitor = (
        and_(
            StockActionState.health == expected_monitor.health,
            StockActionState.checked_at == expected_monitor.checked_at,
            StockActionState.valid_until == expected_monitor.valid_until,
            StockActionState.coverage_start == expected_monitor.coverage_start,
            StockActionState.covered_until == expected_monitor.covered_until,
            StockActionState.staged_continuation == expected_monitor.staged_continuation,
        )
        if expected_monitor is not None
        else true()
    )
    changed = (
        await db.execute(
            update(StockActionState)
            .where(
                StockActionState.coin_id == cid,
                permission,
                identity,
                calendar_permission,
                monitor,
                StockActionState.valid_until > func.clock_timestamp()
                if require_monitor
                else true(),
                StockActionState.admission_generation == evidence.generation
                if require_monitor
                else true(),
                StockActionState.unit_epoch == expected_units
                if expected_units is not None
                else true(),
                StockActionState.epoch == expected_epoch if expected_epoch is not None else true(),
            )
            .values(admission_generation=evidence.generation)
            .returning(StockActionState.coin_id)
        )
    ).scalar_one_or_none()
    if changed is None:
        raise ActionHeld("admission_changed")


async def _mapping(db: AsyncSession, cid: int) -> StockMapping:
    mapping = next((row for row in await load_stock_catalog(db) if row.coin_id == cid), None)
    if mapping is None or not verified_mapping(mapping, await _clock(db)):
        raise ActionHeld("mapping")
    return mapping


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def stock_cash_review_policy() -> Any:
    """Use cash-only trading checks once both database finalizers support them."""
    return func.pg_catalog.to_regprocedure("public.stock_action_is_cash_only(bigint)").is_not(None)


def _cash_only_action(event_id: Any) -> Any:
    revision = StockActionRevision.__table__.alias("cash_review_revision")
    history = select(revision.c.id).where(revision.c.event_id == event_id)
    terms = {
        "event_type": "cash_dividend",
        "identity_verified": True,
        "identity_changed": False,
        "same_boundary_split": False,
    }
    return and_(
        stock_cash_review_policy(),
        history.exists(),
        ~history.where(
            or_(
                revision.c.reason.not_in(("none", "conflicting")),
                ~revision.c.normalized_terms.contains(terms),
            )
        ).exists(),
    )


def _terms(action: NormalizedAction) -> dict[str, Any]:
    return {
        key: value.isoformat()
        if isinstance(value, (datetime, date))
        else str(value)
        if isinstance(value, Decimal)
        else value
        for key, value in asdict(action).items()
        if key not in ("provider_event_id", "observed_at", "source_event_at")
        and (value is not None or not key.startswith("dividend_evidence_"))
    }


def _action(
    revision: StockActionRevision, identity: str = "retained-economic-event"
) -> NormalizedAction:
    data = {
        f.name: revision.normalized_terms[f.name]
        for f in fields(NormalizedAction)
        if f.name in revision.normalized_terms
    }
    for key in ("process_date", "declaration_date", "ex_date", "record_date", "payable_date"):
        if data.get(key) is not None:
            data[key] = date.fromisoformat(data[key])
    for key in ("economic_at", "dividend_evidence_valid_until"):
        if data.get(key) is not None:
            data[key] = datetime.fromisoformat(data[key])
    for key in ("rate", "new_rate", "old_rate"):
        if data.get(key) is not None:
            data[key] = Decimal(data[key])
    return NormalizedAction(
        provider_event_id=identity,
        observed_at=revision.observed_at,
        source_event_at=revision.source_event_at,
        **data,
    )


async def _state(db: AsyncSession, cid: int, generation: int) -> StockActionState:
    state = (
        await db.execute(
            select(StockActionState)
            .where(StockActionState.coin_id == cid)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if state is None:
        state = StockActionState(coin_id=cid, admission_generation=generation)
        db.add(state)
        await db.flush()
    return state


async def _hold(db: AsyncSession, state: StockActionState, at: datetime) -> None:
    # No runtime path clears this persistent boundary. Privileged reconciliation
    # and the monitor explicitly prove which immutable reasons are resolved.
    state.epoch += 1
    state.health = "reconciling"
    state.next_blocking_at = min(state.next_blocking_at, at) if state.next_blocking_at else at
    await db.flush()


async def _no_history_before(db: AsyncSession, coin_id: int, origin: datetime) -> bool:
    # Ingestion holds the instrument gate. The economic journal and fills
    # must both prove that no Birja position existed before this origin.
    movement = StockOwnershipMovement
    prior = exists().where(movement.coin_id == coin_id, movement.economic_at < origin)
    fill = exists().where(Trade.coin_id == coin_id, Trade.created_at < origin)
    return not await db.scalar(select(prior | fill))


async def persist_action_batch(
    db: AsyncSession,
    batch: ActionBatch,
    authority: ProductAdmission | None,
    *,
    account: str = "birja",
    server: str = "birja",
    catalog: CatalogActionAuthority | None = None,
    known_sweep_key: str | None = None,
) -> tuple[PersistedAction, ...]:
    if (
        not isinstance(batch, ActionBatch)
        or len(batch.observations) > 1024
        or len(batch.coverage) > 1024
    ):
        raise ActionHeld("invalid_batch")
    if known_sweep_key is not None and (
        not _sweep_key(known_sweep_key)
        or not any(fragment.kind == "known_id" for fragment in batch.coverage)
    ):
        raise ActionHeld("invalid_known_id_proof")
    cids = {row.action.coin_id for row in batch.observations}
    missing = []
    for coverage in batch.coverage:
        if (
            coverage.kind == "known_id"
            and coverage.reason == "missing_or_uncertain"
            and coverage.start == coverage.end
        ):
            source = (
                await db.execute(
                    select(StockActionSource).where(
                        StockActionSource.provider == "alpaca",
                        StockActionSource.product == "actions",
                        StockActionSource.provider_event_id == coverage.start,
                    )
                )
            ).scalar_one_or_none()
            if source is None:
                raise ActionHeld("unknown_missing_identity")
            event = cast(StockActionEvent, await db.get(StockActionEvent, source.event_id))
            cids.add(event.coin_id)
            missing.append(source)
    if not cids:
        return ()
    if len(cids) != 1:
        raise ActionHeld("one_instrument_per_transaction")
    cid = next(iter(cids))
    await _action_gate(db, cid, catalog)
    now = await _clock(db)
    mapping: StockMapping | None = None
    evidence: ProductAdmission | None = None
    calendar: ProductAdmission | None = None
    if catalog is None:
        if authority is None:
            raise ActionHeld("admission")
        capability = (
            "replay" if any(row.mutation != "snapshot" for row in batch.observations) else "rest"
        )
        evidence = await _authority(
            db, authority, capability=capability, account=account, server=server
        )
        mapping = await _mapping(db, cid)
        symbol = mapping.symbol
        generation = evidence.generation
    else:
        if (account, server) != (catalog.binding.account, catalog.binding.server):
            raise ActionHeld("admission")
        await _check_catalog_action(db, catalog)
        symbol = catalog.ticker
        generation = catalog.admission_id
    state = await _state(db, cid, generation)
    if catalog is not None and state.admission_generation != generation:
        state.admission_generation = generation
        state.valid_until = None
        await _hold(db, state, now)
    results = []
    for observation in batch.observations:
        action = observation.action
        if (
            not utc(action.observed_at)
            or action.observed_at > await _clock(db)
            or action.symbol != symbol
        ):
            raise ActionHeld("invalid_observation")
        source = (
            await db.execute(
                select(StockActionSource).where(
                    StockActionSource.provider == "alpaca",
                    StockActionSource.product == "actions",
                    StockActionSource.provider_event_id == action.provider_event_id,
                )
            )
        ).scalar_one_or_none()
        terms = _terms(action)
        if catalog is not None:
            terms.update(
                {
                    "catalog_id": str(catalog.binding.catalog_id),
                    "listing_id": str(catalog.binding.listing_id),
                    "provider_asset_id": catalog.binding.provider_asset_id,
                    "catalog_admission_id": str(generation),
                }
            )
        elif action.dividend_evidence_ref is not None and mapping is not None:
            terms["provider_asset_id"] = mapping.provider_asset_id
        catalog_symbol = symbol if catalog is not None else None
        classification = classify_action(action, catalog_symbol=catalog_symbol)
        kind, reason = classification.kind, classification.reason
        verified_cutoff = action.economic_at if kind == "supported_forward_split" else None
        if catalog is None and kind == "supported_dividend":
            # Retained internal fixtures predate the reviewed wire evidence.
            calendar = await _load_admission(db, "calendar")
            cutoff = dividend_cutoff(
                action,
                cast(StockMapping, mapping).listing_exchange,
                now,
                calendar,
                account=account,
                server=server,
            )
            verified_cutoff = cutoff.cutoff if cutoff is not None else None
            if action.dividend_evidence_ref is not None and verified_cutoff is None:
                kind, reason = "uncertain", "conflicting"
        if catalog is not None and kind in ("supported_dividend", "supported_forward_split"):
            if kind == "supported_dividend":
                cutoff = dividend_cutoff(
                    action,
                    catalog.binding.listing_exchange,
                    now,
                    catalog.calendar,
                    account=account,
                    server=server,
                    catalog_symbol=catalog_symbol,
                )
                verified_cutoff = cutoff.cutoff if cutoff is not None else None
            elif not any(
                session.exchange == catalog.binding.listing_exchange
                and session.session_date == action.ex_date
                and session.opens_at == verified_cutoff
                for session in build_sessions(now, catalog.calendar, account=account, server=server)
            ):
                verified_cutoff = None
            if verified_cutoff is None:
                kind, reason = "uncertain", "conflicting"
        review = None
        if kind == "supported_dividend" and action.dividend_evidence_ref is not None:
            review = _review_of_dividend(
                action,
                action.provider_event_id,
                now,
                evidence=evidence,
                mapping=mapping,
                catalog=catalog,
                account=account,
                server=server,
            )
            if (
                review is None
                or review.evidence_ref != action.dividend_evidence_ref
                or review.evidence_digest != action.dividend_evidence_digest
                or action.dividend_evidence_valid_until is None
                or not now < action.dividend_evidence_valid_until <= review.valid_until
            ):
                kind, reason = "uncertain", "conflicting"
                review = None
                terms["ingest_hold"] = "dividend_evidence_unavailable"
        if source is None:
            candidates = (
                (
                    await db.execute(
                        select(StockActionRevision)
                        .join(StockActionEvent, StockActionEvent.id == StockActionRevision.event_id)
                        .where(
                            StockActionEvent.coin_id == cid,
                            StockActionRevision.id == StockActionEvent.current_revision_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            # Another ID on the same type/date may be a replacement or alias.
            # Preserve as held separate candidate, never guess economic linkage.
            if any(
                r.normalized_terms.get("event_type") == action.event_type
                and r.normalized_terms.get("ex_date") == terms.get("ex_date")
                for r in candidates
            ):
                kind, reason = "uncertain", "conflicting"
                terms["ingest_hold"] = "suspected_alias"
            if (
                catalog is not None
                and kind in {"supported_dividend", "supported_forward_split"}
                and verified_cutoff is not None
                and state.journal_start_at == catalog.journal_origin
                and verified_cutoff < catalog.journal_origin
                and await _no_history_before(db, cid, catalog.journal_origin)
            ):
                # This action predates the proved empty book. A future
                # delivery with a post-origin cutoff can still be ingested.
                continue
            event = StockActionEvent(
                coin_id=cid, economic_key=str(uuid4()), first_observed_at=action.observed_at
            )
            db.add(event)
            await db.flush()
            source = StockActionSource(
                event_id=event.id,
                provider="alpaca",
                product="actions",
                provider_event_id=action.provider_event_id,
            )
            db.add(source)
            await db.flush()
        else:
            event = cast(
                StockActionEvent,
                await db.get(StockActionEvent, source.event_id, populate_existing=True),
            )
            if event.coin_id != cid:
                raise ActionHeld("identity_conflict")
            if observation.cursor is not None:
                recorded = (
                    await db.execute(
                        select(StockActionRevision)
                        .join(
                            StockActionObservation,
                            StockActionObservation.revision_id == StockActionRevision.id,
                        )
                        .where(
                            StockActionObservation.source_id == source.id,
                            StockActionObservation.mutation_id == observation.cursor,
                        )
                    )
                ).scalar_one_or_none()
                if recorded is not None:
                    # Inclusive replay can redeliver A after B became current.
                    # Compare A with its own immutable observation, never B;
                    # do not manufacture a historical revision or rewind state.
                    recorded_terms = {
                        k: v for k, v in recorded.normalized_terms.items() if k != "ingest_hold"
                    }
                    # The current calendar can change this flag on an otherwise identical
                    # historical provider mutation.
                    featured_calendar_change = (
                        catalog is None
                        and action.event_type == "cash_dividend"
                        and isinstance(recorded_terms.get("dates_verified"), bool)
                        and (recorded_terms | {"dates_verified": action.dates_verified}) == terms
                    )
                    if recorded_terms != terms and not (
                        featured_calendar_change
                        or catalog is not None
                        and _same_catalog_terms(recorded_terms, terms)
                        or kind == recorded.classification == "supported_dividend"
                        and review is not None
                        and recorded.verified_cutoff == verified_cutoff
                        and _same_dividend_economics(recorded_terms, terms)
                    ):
                        raise ActionHeld("mutation_conflict")
                    results.append(
                        PersistedAction(
                            event.id, recorded.id, recorded.classification, recorded.reason
                        )
                    )
                    continue
        previous = (
            await db.get(StockActionRevision, event.current_revision_id)
            if event.current_revision_id
            else None
        )
        if (
            previous is not None
            and kind == "supported_dividend"
            and review is not None
            and previous.normalized_terms.get("dividend_evidence_ref") is not None
            and any(
                previous.normalized_terms.get(field) is not None
                and previous.normalized_terms[field] != terms.get(field)
                for field in ("catalog_id", "listing_id", "provider_asset_id")
            )
        ):
            kind, reason = "uncertain", "identity_change"
            review = None
            terms["ingest_hold"] = "dividend_identity_changed"
        fingerprint = _digest(terms)
        identical = (
            previous is not None
            and {k: v for k, v in previous.normalized_terms.items() if k != "ingest_hold"} == terms
        )
        renewed_unchanged = (
            previous is not None
            and previous.source_id == source.id
            and review is not None
            and previous.classification == "supported_dividend"
            and previous.verified_cutoff == verified_cutoff
            and _same_dividend_economics(previous.normalized_terms, terms)
        )
        if renewed_unchanged:
            identical = True
        cycle_id = None
        if (
            known_sweep_key is not None
            and renewed_unchanged
            and previous is not None
            and previous.observed_at < action.observed_at
            and observation.mutation == "snapshot"
            and observation.cursor is None
            and any(
                fragment.kind == "known_id"
                and fragment.start == fragment.end == action.provider_event_id
                and fragment.complete
                for fragment in batch.coverage
            )
        ):
            cycle_id = known_sweep_key
            found = await db.scalar(
                select(StockActionObservation.id)
                .where(
                    StockActionObservation.source_id == source.id,
                    StockActionObservation.revision_id == previous.id,
                    StockActionObservation.admission_generation == generation,
                    StockActionObservation.cycle_id == cycle_id,
                    StockActionObservation.source_kind == "rest",
                )
                .limit(1)
            )
            if found is not None:
                results.append(
                    PersistedAction(event.id, previous.id, previous.classification, previous.reason)
                )
                continue
        applied = None
        if not identical:
            applied = (
                await db.execute(
                    select(StockSplitApplication.id).where(
                        StockSplitApplication.economic_event_id == event.id
                    )
                )
            ).scalar_one_or_none()
            if (
                catalog is not None
                and applied is not None
                and previous is not None
                and _same_catalog_terms(previous.normalized_terms, terms)
            ):
                # Renewing authority for the same terms preserves the split's
                # applied revision, including across a verified ticker change.
                identical = True
        if not identical:
            latest = (
                await db.execute(
                    select(func.max(StockOwnershipMovement.economic_at)).where(
                        StockOwnershipMovement.coin_id == cid
                    )
                )
            ).scalar_one()
            if applied is not None or (
                action.economic_at is not None
                and (catalog is None or action.event_type == "forward_split")
                and latest is not None
                and action.economic_at <= latest
            ):
                terms["ingest_hold"] = (
                    "applied_revision_changed" if applied is not None else "late_effective_event"
                )
                kind, reason = "uncertain", "conflicting"
            old = (
                await db.execute(
                    select(StockActionRevision).where(
                        StockActionRevision.event_id == event.id,
                        StockActionRevision.fingerprint == _digest(terms),
                    )
                )
            ).scalar_one_or_none()
            if old is not None:
                # Old source facts reappearing do not rewind the current pointer.
                terms["ingest_hold"] = "historical_revision_reappeared"
                kind, reason = "uncertain", "conflicting"
            fingerprint = _digest(terms)
            revision = (
                await db.execute(
                    select(StockActionRevision).where(
                        StockActionRevision.event_id == event.id,
                        StockActionRevision.fingerprint == fingerprint,
                    )
                )
            ).scalar_one_or_none()
            if revision is None:
                ordinal = (
                    await db.execute(
                        select(func.max(StockActionRevision.ordinal)).where(
                            StockActionRevision.event_id == event.id
                        )
                    )
                ).scalar_one() or 0
                revision = StockActionRevision(
                    event_id=event.id,
                    source_id=source.id,
                    ordinal=ordinal + 1,
                    fingerprint=fingerprint,
                    mutation_kind=observation.mutation,
                    source_mutation_id=observation.cursor,
                    source_event_at=observation.source_at or action.source_event_at,
                    observed_at=action.observed_at,
                    admission_generation=generation,
                    normalized_terms=terms,
                    classification=kind,
                    reason=reason,
                    verified_cutoff=verified_cutoff
                    if kind in ("supported_dividend", "supported_forward_split")
                    else None,
                    units=action.units,
                )
                db.add(revision)
                await db.flush()
            event.current_revision_id = revision.id
            state.epoch += 1
            if kind not in ("supported_dividend", "supported_forward_split"):
                if not await db.scalar(select(_cash_only_action(event.id))):
                    await _hold(db, state, now)
            elif action.economic_at is not None and (
                kind == "supported_forward_split"
                or catalog is None
                and not await db.scalar(select(stock_cash_review_policy()))
            ):
                state.next_blocking_at = (
                    min(state.next_blocking_at, action.economic_at)
                    if state.next_blocking_at
                    else action.economic_at
                )
        else:
            revision = cast(StockActionRevision, previous)
        db.add(
            StockActionObservation(
                event_id=event.id,
                source_id=source.id,
                revision_id=revision.id,
                mutation_id=observation.cursor,
                observed_at=action.observed_at,
                admission_generation=generation,
                source_kind="replay" if observation.mutation != "snapshot" else "rest",
                cycle_id=cycle_id or str(uuid4()),
            )
        )
        results.append(
            PersistedAction(event.id, revision.id, revision.classification, revision.reason)
        )
    for source in missing:
        missing_event = cast(
            StockActionEvent,
            await db.get(StockActionEvent, source.event_id, populate_existing=True),
        )
        db.add(
            StockActionObservation(
                event_id=missing_event.id,
                source_id=source.id,
                revision_id=missing_event.current_revision_id,
                mutation_id=None,
                observed_at=await _clock(db),
                admission_generation=generation,
                source_kind="missing_or_uncertain",
                cycle_id=str(uuid4()),
            )
        )
        await _hold(db, state, await _clock(db))
    await db.flush()
    if catalog is not None:
        await _check_catalog_action(db, catalog)
    else:
        await _guard(
            db, cid, cast(ProductAdmission, evidence), cast(StockMapping, mapping), calendar
        )
    return tuple(results)


async def apply_due_actions(
    db: AsyncSession,
    coin_id: int,
    now: datetime | None = None,
    *,
    account: str = "birja",
    server: str = "birja",
    catalog: CatalogActionAuthority | None = None,
) -> tuple[int, ...]:
    """Apply due splits once. Only post-lock database time is authoritative."""
    await _action_gate(db, coin_id, catalog)
    evidence: ProductAdmission | None = None
    mapping: StockMapping | None = None
    if catalog is None:
        evidence = await _authority(db, account=account, server=server)
        mapping = await _mapping(db, coin_id)
        generation = evidence.generation
    else:
        if (account, server) != (catalog.binding.account, catalog.binding.server):
            raise ActionHeld("admission")
        await _check_catalog_action(db, catalog)
        generation = catalog.admission_id
    state, rows = await assert_ownership_consistent(db, coin_id)
    # Instrument gate precedes deterministic root locks and then holding locks.
    # Re-read active state after waits; a frozen sibling remains in complete
    # consistency validation but never receives a later split movement.
    await db.execute(text("SELECT public.lock_stock_portfolio_roots(:coin)"), {"coin": coin_id})
    holders = list(
        (
            await db.execute(
                select(Holding)
                .join(Account, Account.id == Holding.portfolio_id)
                .where(Holding.coin_id == coin_id, Account.closed_at.is_(None))
                .order_by(Holding.portfolio_id, Holding.id)
                .with_for_update(of=Holding)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    state, rows = await assert_ownership_consistent(db, coin_id)
    checked = await _clock(db)
    if (
        state.health != "current"
        or state.valid_until is None
        or checked >= state.valid_until
        or state.admission_generation != generation
        or (catalog is not None and not await _check_catalog_action(db, catalog, state=state))
    ):
        await _hold(db, state, checked)
        return ()
    if await persistent_action_holds(db, coin_id, units_only=True):
        await _hold(db, state, checked)
        return ()
    revisions = list(
        (
            await db.execute(
                select(StockActionRevision)
                .join(
                    StockActionEvent, StockActionEvent.current_revision_id == StockActionRevision.id
                )
                .where(
                    StockActionEvent.coin_id == coin_id,
                    StockActionRevision.classification == "supported_forward_split",
                )
                .order_by(StockActionRevision.verified_cutoff, StockActionRevision.id)
            )
        ).scalars()
    )
    result = []
    changed_effects = False
    for revision in revisions:
        existing = (
            await db.execute(
                select(StockSplitApplication).where(
                    StockSplitApplication.economic_event_id == revision.event_id
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            result.append(existing.id)
            continue
        action = _action(revision)
        cutoff = revision.verified_cutoff
        checked = await _clock(db)
        if cutoff is None or cutoff > checked:
            break
        if (
            state.complete_from is None
            or cutoff < state.complete_from
            or (rows and rows[-1].economic_at >= cutoff)
            or (
                catalog is not None
                and (
                    state.covered_until is None
                    or cutoff > state.covered_until
                    or not _current_catalog_revision(revision, catalog)
                )
            )
        ):
            await _hold(db, state, checked)
            break
        # Split arithmetic's identifier is opaque; pass roots, not repeated users.
        owners = [SplitOwner(h.portfolio_id, h.quantity, h.cost_basis) for h in holders]
        plan = plan_forward_split(
            action, owners, catalog_symbol=catalog.ticker if catalog is not None else None
        )
        if not plan.allowed:
            await _hold(db, state, checked)
            break
        if catalog is None:
            await _authority(db, evidence, account=account, server=server)
        elif not await _check_catalog_action(db, catalog, state=state):
            raise ActionHeld("monitor_unavailable")
        active_roots = {h.portfolio_id for h in holders}
        before = portfolio_digest_rows(
            rows,
            rows[-1].sequence if rows else 0,
            coin_id,
            state.unit_epoch,
            {r.portfolio_id for r in rows} - active_roots,
        )
        adjusted_by_root = {h.user_id: h for h in plan.owners}
        next_sequence = rows[-1].sequence if rows else 0
        after = []
        for pid, uid, cid, qty, basis, sequence, _ in before:
            adjusted = adjusted_by_root[pid]
            if Decimal(qty) > 0:
                next_sequence += 1
                sequence = next_sequence
            after.append(
                (
                    pid,
                    uid,
                    cid,
                    format(adjusted.quantity, ".8f"),
                    basis,
                    sequence,
                    state.unit_epoch + 1,
                )
            )
        processed_at = await _clock(db)
        await assert_stock_terminal_clock(db, coin_id, processed_at)
        application = StockSplitApplication(
            coin_id=coin_id,
            economic_event_id=revision.event_id,
            revision_id=revision.id,
            new_rate=format(cast(Decimal, action.new_rate), "f"),
            old_rate=format(cast(Decimal, action.old_rate), "f"),
            cutoff=cutoff,
            prior_unit_epoch=state.unit_epoch,
            new_unit_epoch=state.unit_epoch + 1,
            sequence_boundary=rows[-1].sequence if rows else 0,
            before_digest=ownership_digest(before),
            after_digest=ownership_digest(after),
            owner_digest_version=2,
            processed_at=processed_at,
        )
        db.add(application)
        state.unit_epoch += 1
        state.epoch += 1
        state.quote_not_before = cutoff
        await db.flush()
        for original, adjusted in zip(holders, plan.owners, strict=True):
            if original.quantity > 0:
                await append_stock_movement(
                    db,
                    StockMovementInput(
                        original.user_id,
                        coin_id,
                        adjusted.quantity - original.quantity,
                        original.cost_basis,
                        "split:" + str(application.id),
                        application_id=application.id,
                        portfolio_id=original.portfolio_id,
                    ),
                )
        state, rows = await assert_ownership_consistent(db, coin_id)
        state.sequence = rows[-1].sequence if rows else 0
        result.append(application.id)
        changed_effects = True
    if state.health == "current" and (
        catalog is not None or await db.scalar(select(stock_cash_review_policy()))
    ):
        state.next_blocking_at = await db.scalar(
            select(func.min(StockActionRevision.verified_cutoff))
            .join(StockActionEvent, StockActionEvent.current_revision_id == StockActionRevision.id)
            .where(
                StockActionEvent.coin_id == coin_id,
                StockActionRevision.classification == "supported_forward_split",
                ~exists(
                    select(StockSplitApplication.id).where(
                        StockSplitApplication.economic_event_id == StockActionEvent.id
                    )
                ),
            )
        )
    await db.flush()
    if catalog is not None:
        if not await _check_catalog_action(db, catalog, state=state if changed_effects else None):
            raise ActionHeld("monitor_unavailable")
    else:
        await _guard(
            db,
            coin_id,
            cast(ProductAdmission, evidence),
            cast(StockMapping, mapping),
            require_monitor=changed_effects,
            expected_units=state.unit_epoch,
            expected_epoch=state.epoch,
        )
    return tuple(result)


def resolved_action_event(event: Any) -> Any:
    """Exact immutable-history disposition, reusable inside final SQL snapshots.

    History aggregation stays on PostgreSQL and is bounded to 129 IDs: reviewed
    operations accept at most 128. Oversized history cannot match an old audit.
    JSON casts are CASE guarded, rather than relying on WHERE evaluation order.
    """
    audit = StockActionResolution.__table__.alias("hold_audit")
    revision = StockActionRevision.__table__.alias("hold_history")
    observation = StockActionObservation.__table__.alias("hold_observation")
    bounded_ids = (
        select(revision.c.id)
        .where(revision.c.event_id == event.c.id)
        .order_by(revision.c.id)
        .limit(129)
        .correlate(event)
        .subquery()
    )
    ids = select(
        func.jsonb_agg(aggregate_order_by(bounded_ids.c.id, bounded_ids.c.id))
    ).scalar_subquery()
    observed_id = audit.c.evidence["observation_id"].astext
    safe_observed_id = case(
        (observed_id.op("~")(r"^[0-9]{1,16}$"), sql_cast(observed_id, BigInteger)),
        else_=0,
    )
    newer_uncertainty = exists(
        select(observation.c.id)
        .where(
            observation.c.event_id == event.c.id,
            observation.c.id > safe_observed_id,
            observation.c.source_kind == "missing_or_uncertain",
        )
        .correlate(event, audit)
    )
    return exists(
        select(audit.c.id)
        .where(
            audit.c.event_id == event.c.id,
            audit.c.coin_id == event.c.coin_id,
            audit.c.expected_revision == event.c.current_revision_id,
            audit.c.decision.in_(
                ("confirm_no_effect", "accept_corrected_supported_revision", "link_verified_alias")
            ),
            audit.c.evidence["format"] == literal(1, type_=JSONB),
            audit.c.evidence["held_revision_ids"] == ids,
            ~newer_uncertainty,
        )
        .correlate(event)
    )


def action_hold_queries(coin_id: Any, *, units_only: bool = False) -> tuple[Any, Any]:
    """Return unresolved revision reasons and material uncertainty SQL queries."""
    event = StockActionEvent.__table__
    revision = StockActionRevision.__table__
    observation = StockActionObservation.__table__
    unresolved = ~resolved_action_event(event)
    held = (
        select(revision.c.reason)
        .join(event, event.c.id == revision.c.event_id)
        .where(
            event.c.coin_id == coin_id,
            revision.c.classification.not_in(("supported_dividend", "supported_forward_split")),
            unresolved,
        )
    )
    if units_only:
        held = held.where(~_cash_only_action(event.c.id))
    missing = (
        select(observation.c.id)
        .join(event, event.c.id == observation.c.event_id)
        .where(
            event.c.coin_id == coin_id,
            observation.c.source_kind == "missing_or_uncertain",
            unresolved,
        )
    )
    return held, missing


async def persistent_action_holds(
    db: AsyncSession, coin_id: int, *, units_only: bool = False
) -> tuple[str, ...]:
    """Reasons survive healthy polls; exact reviewed history alone clears them."""
    held_query, missing_query = action_hold_queries(coin_id, units_only=units_only)
    held = list((await db.execute(held_query.distinct())).scalars())
    if (await db.execute(missing_query.limit(1))).scalar_one_or_none() is not None:
        held.append("source_gap")
    return tuple(sorted(set(held)))


@dataclass(frozen=True)
class EntitlementSnapshot:
    id: int
    event_id: int
    portfolio_id: int
    user_id: int
    revision_id: int
    cutoff: datetime
    cutoff_rule: str
    units_basis: str
    unit_epoch: int
    last_movement_sequence: int
    eligible_quantity: Decimal
    state: str
    version: int
    supersedes_id: int | None
    fingerprint: str


def _snapshot(row: StockDividendEntitlement) -> EntitlementSnapshot:
    return EntitlementSnapshot(
        **{f.name: getattr(row, f.name) for f in fields(EntitlementSnapshot)}
    )


async def latest_verified_entitlements(
    db: AsyncSession,
    event_id: int,
) -> tuple[EntitlementSnapshot, ...]:
    """Latest active-root snapshot; held replacements never expose old eligibility."""
    event = await db.get(StockActionEvent, event_id, populate_existing=True)
    if event is None:
        raise ActionHeld("unknown_event")
    latest = list(
        (
            await db.execute(
                select(StockDividendEntitlement)
                .join(
                    Account,
                    (Account.id == StockDividendEntitlement.portfolio_id)
                    & (Account.user_id == StockDividendEntitlement.user_id),
                )
                .where(StockDividendEntitlement.event_id == event_id, Account.closed_at.is_(None))
                .order_by(
                    StockDividendEntitlement.portfolio_id,
                    StockDividendEntitlement.version.desc(),
                    StockDividendEntitlement.id.desc(),
                )
            )
        ).scalars()
    )
    seen = set()
    result = []
    for row in latest:
        if row.portfolio_id in seen:
            continue
        seen.add(row.portfolio_id)
        if row.state == "eligible" and row.revision_id == event.current_revision_id:
            result.append(_snapshot(row))
    return tuple(result)


async def _completed_dividend_scope(
    db: AsyncSession,
    state: StockActionState,
    cutoff: CutoffEvidence,
    at: datetime,
    *,
    evidence: ProductAdmission | None,
    catalog: CatalogActionAuthority | None,
    account: str,
    server: str,
    required: bool,
) -> bool:
    stage = state.staged_continuation or {}
    marker = stage.get("last_completed")
    if not isinstance(marker, dict) or "segment_days" not in marker:
        # Retained snapshots predate the versioned completion witness.
        return not required
    segment_days = marker["segment_days"]
    if (
        type(segment_days) is not int
        or not 1 <= segment_days <= 366
        or state.coverage_start is None
        or state.covered_until is None
        or state.checked_at is None
        or not state.coverage_start <= state.covered_until <= state.checked_at <= at
        or stage.get("state_epoch") != state.epoch
        or marker.get("calendar_generation") != cutoff.calendar_generation
        or marker.get("start") != state.coverage_start.isoformat()
        or marker.get("end") != state.covered_until.isoformat()
        or marker.get("checked_at") != state.checked_at.isoformat()
        or not _sweep_key(marker.get("known_sweep_key"))
        or not _sweep_key(marker.get("policy_key"))
        or stage.get("policy_key") != marker.get("policy_key")
    ):
        return False
    from app.tasks.stock_actions import (
        _catalog_cohort_key,
        _catalog_proof_key,
        _featured_proof_key,
        _terminal_witness,
    )

    if catalog is not None:
        policy = _catalog_proof_key(catalog, 90, segment_days)
        if stage.get("completed_policy") != policy:
            return False
        single = _catalog_cohort_key([(state.coin_id, policy)])
        # A grouped replay can start at another listing's earlier origin.
        minimum_start = state.coverage_start if marker["policy_key"] == single else None
        return (
            _terminal_witness(marker.get("replay"), state.covered_until, minimum_start) is not None
        )
    if _terminal_witness(marker.get("replay"), state.covered_until, state.coverage_start) is None:
        return False
    calendar = await _load_admission(db, "calendar")
    reference = await _load_admission(db, "reference")
    if evidence is None or calendar is None or reference is None:
        return False
    policy = _featured_proof_key(
        {"actions": evidence, "calendar": calendar, "reference": reference},
        await load_stock_catalog(db),
        {"account": account, "server": server},
        state.coverage_start,
        segment_days,
    )
    return policy == stage.get("policy_key")


async def current_dividend_revision(
    db: AsyncSession,
    revision: StockActionRevision,
    action: NormalizedAction,
    cutoff: CutoffEvidence,
    state: StockActionState,
    at: datetime,
    *,
    evidence: ProductAdmission | None,
    mapping: StockMapping | None,
    catalog: CatalogActionAuthority | None,
    account: str,
    server: str,
    require_completed: bool = False,
    historical: bool = True,
) -> bool:
    """Prove current rights for the exact revision without rewriting its economic history."""
    generation = (
        catalog.admission_id if catalog is not None else evidence.generation if evidence else None
    )
    if (
        revision.classification != "supported_dividend"
        or state.admission_generation != generation
        or state.health != "current"
        or state.valid_until is None
        or at >= state.valid_until
        or state.coverage_start is None
        or state.covered_until is None
        or state.journal_start_at is None
        or state.complete_from is None
        or not state.journal_start_at <= state.complete_from <= cutoff.cutoff
        or cutoff.cutoff < state.coverage_start
        or (historical and (cutoff.cutoff > at or cutoff.cutoff > state.covered_until))
        or not await _completed_dividend_scope(
            db,
            state,
            cutoff,
            at,
            evidence=evidence,
            catalog=catalog,
            account=account,
            server=server,
            required=require_completed,
        )
    ):
        return False
    revision_current = revision.admission_generation == generation and (
        catalog is None or _current_catalog_revision(revision, catalog)
    )
    if action.dividend_evidence_ref is None:
        # Retained internal and catalog fixture proof precedes reviewed wire terms.
        return (
            not require_completed
            and revision_current
            and (catalog is None or cutoff.cutoff == revision.verified_cutoff)
        )
    terms = revision.normalized_terms
    if (
        cutoff.cutoff != revision.verified_cutoff
        or (
            catalog is None
            and (mapping is None or terms.get("provider_asset_id") != mapping.provider_asset_id)
        )
        or (
            catalog is not None
            and (
                terms.get("catalog_id"),
                terms.get("listing_id"),
                terms.get("provider_asset_id"),
                action.symbol,
            )
            != (
                str(catalog.binding.catalog_id),
                str(catalog.binding.listing_id),
                catalog.binding.provider_asset_id,
                catalog.ticker,
            )
        )
    ):
        return False
    source = await db.get(StockActionSource, revision.source_id)
    if source is None or (source.event_id, source.provider, source.product) != (
        revision.event_id,
        "alpaca",
        "actions",
    ):
        return False
    review = _review_of_dividend(
        action,
        source.provider_event_id,
        at,
        evidence=evidence,
        mapping=mapping,
        catalog=catalog,
        account=account,
        server=server,
    )
    if review is None:
        return False
    if catalog is None:
        reference = await _load_admission(db, "reference")
        if not all(
            evaluate_admission(
                reference, "reference", purpose, at, account=account, server=server
            ).allowed
            for purpose in ("collection", "derived", "retention")
        ):
            return False
    if (
        revision_current
        and (review.evidence_ref, review.evidence_digest)
        == (action.dividend_evidence_ref, action.dividend_evidence_digest)
        and action.dividend_evidence_valid_until is not None
        and at < action.dividend_evidence_valid_until <= review.valid_until
    ):
        return True
    stage = state.staged_continuation or {}
    completed = stage.get("last_completed")
    key = (
        completed.get("known_sweep_key")
        if isinstance(completed, dict)
        and completed.get("calendar_generation") == cutoff.calendar_generation
        else None
    )
    if not _sweep_key(key) or state.checked_at is None:
        return False
    return bool(await _revision_observation(db, revision, state, known_sweep=key))


async def _revision_observation(
    db: AsyncSession,
    revision: StockActionRevision,
    state: StockActionState,
    *,
    known_sweep: str | None,
) -> int | None:
    if state.checked_at is None:
        return None
    observation = StockActionObservation
    query = select(observation.id).where(
        observation.event_id == revision.event_id,
        observation.revision_id == revision.id,
        observation.source_id == revision.source_id,
        observation.admission_generation == state.admission_generation,
        observation.observed_at <= state.checked_at,
    )
    if known_sweep is None:
        query = query.where(observation.source_kind.in_(("rest", "replay")))
    else:
        query = query.where(
            observation.source_kind == "rest",
            observation.mutation_id.is_(None),
            observation.cycle_id == known_sweep,
            observation.observed_at > revision.observed_at,
        )
    return cast(int | None, await db.scalar(query.order_by(observation.id.desc()).limit(1)))


async def _verified_dividend_history(
    db: AsyncSession,
    revision: StockActionRevision,
    action: NormalizedAction,
    cutoff: CutoffEvidence,
    state: StockActionState,
    now: datetime,
    *,
    evidence: ProductAdmission | None,
    mapping: StockMapping | None,
    catalog: CatalogActionAuthority | None,
    account: str,
    server: str,
    require_completed: bool = False,
    historical: bool = True,
) -> bool:
    return (
        not await persistent_action_holds(db, state.coin_id)
        and (catalog is None or await _check_catalog_action(db, catalog, state=state))
        and await current_dividend_revision(
            db,
            revision,
            action,
            cutoff,
            state,
            now,
            evidence=evidence,
            mapping=mapping,
            catalog=catalog,
            account=account,
            server=server,
            require_completed=require_completed,
            historical=historical,
        )
    )


async def _dividend_cutoff_units(
    db: AsyncSession, coin_id: int, action: NormalizedAction, cutoff: CutoffEvidence
) -> tuple[int, bool]:
    applications = list(
        (
            await db.scalars(
                select(StockSplitApplication)
                .where(StockSplitApplication.coin_id == coin_id)
                .order_by(StockSplitApplication.new_unit_epoch)
            )
        ).all()
    )
    units = sum(application.cutoff < cutoff.cutoff for application in applications)
    boundary = [application for application in applications if application.cutoff == cutoff.cutoff]
    if bool(boundary) != bool(action.same_boundary_split):
        return units, False
    if boundary and action.units == "post_split" and action.economic_order == 2:
        units = boundary[0].new_unit_epoch
    unresolved = await db.scalar(
        select(StockActionRevision.id)
        .join(StockActionEvent, StockActionEvent.current_revision_id == StockActionRevision.id)
        .where(
            StockActionEvent.coin_id == coin_id,
            StockActionRevision.classification == "supported_forward_split",
            StockActionRevision.verified_cutoff <= cutoff.cutoff,
            ~exists(
                select(StockSplitApplication.id).where(
                    StockSplitApplication.economic_event_id == StockActionEvent.id
                )
            ),
        )
        .limit(1)
    )
    return units, unresolved is None


async def derive_dividend_entitlements(
    db: AsyncSession,
    event_id: int,
    *,
    account: str = "birja",
    server: str = "birja",
    catalog: CatalogActionAuthority | None = None,
) -> tuple[EntitlementSnapshot, ...]:
    """Retain historical eligibility, never cash/payment/History publication.

    Unverified snapshots carry an explicit unverified rule and zero eligible
    quantity, not a guessed economic cutoff. Prior verified terms remain intact.
    """
    event = await db.get(StockActionEvent, event_id)
    if event is None:
        raise ActionHeld("unknown_event")
    await _action_gate(db, event.coin_id, catalog)
    event = cast(StockActionEvent, await db.get(StockActionEvent, event_id, populate_existing=True))
    evidence: ProductAdmission | None = None
    mapping: StockMapping | None = None
    if catalog is None:
        evidence = await _authority(db, account=account, server=server)
        mapping = await _mapping(db, event.coin_id)
        generation = evidence.generation
        exchange = mapping.listing_exchange
        calendar = await _load_admission(db, "calendar")
    else:
        if (account, server) != (catalog.binding.account, catalog.binding.server):
            raise ActionHeld("admission")
        await _check_catalog_action(db, catalog)
        generation = catalog.admission_id
        exchange = catalog.binding.listing_exchange
        calendar = catalog.calendar
    revision = (
        await db.get(StockActionRevision, event.current_revision_id)
        if event.current_revision_id
        else None
    )
    if revision is None:
        raise ActionHeld("missing_revision")
    action = _action(revision)
    if action.event_type != "cash_dividend":
        raise ActionHeld("not_dividend")
    state = await _state(db, event.coin_id, generation)
    now = await _clock(db)
    cutoff = dividend_cutoff(
        action,
        exchange,
        now,
        calendar,
        account=account,
        server=server,
        catalog_symbol=catalog.ticker if catalog is not None else None,
    )
    classification = "cancelled" if action.cancelled else "eligible"
    rows = list(
        (
            await db.execute(
                select(StockOwnershipMovement)
                .where(StockOwnershipMovement.coin_id == event.coin_id)
                .order_by(StockOwnershipMovement.sequence)
            )
        ).scalars()
    )
    prior = list(
        (
            await db.execute(
                select(StockDividendEntitlement)
                .where(StockDividendEntitlement.event_id == event_id)
                .order_by(
                    StockDividendEntitlement.version.desc(), StockDividendEntitlement.id.desc()
                )
            )
        ).scalars()
    )
    holders = (
        (await db.execute(select(Holding.portfolio_id).where(Holding.coin_id == event.coin_id)))
        .scalars()
        .all()
    )
    candidates = {r.portfolio_id for r in rows} | {r.portfolio_id for r in prior} | set(holders)
    # The instrument gate precedes root locks. The scheduler's private lock-only
    # routine never grants cash UPDATE; INSERT guards recheck any sold-out root.
    await db.execute(
        text("SELECT public.lock_stock_portfolio_roots(:coin)"), {"coin": event.coin_id}
    )
    roots = list(
        (
            await db.execute(
                select(Account)
                .where(Account.id.in_(candidates), Account.closed_at.is_(None))
                .order_by(Account.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    await db.refresh(state)
    now = await _clock(db)
    verified = cutoff is not None and await _verified_dividend_history(
        db,
        revision,
        action,
        cutoff,
        state,
        now,
        evidence=evidence,
        mapping=mapping,
        catalog=catalog,
        account=account,
        server=server,
    )
    units = 0
    if cutoff is not None:
        units, units_verified = await _dividend_cutoff_units(db, event.coin_id, action, cutoff)
        verified = verified and units_verified
    if classification != "cancelled" and not verified:
        classification = "held"
    quantities = {}
    if verified:
        try:
            for root in roots:
                quantities[root.id] = await reconstruct_stock_quantity(
                    db, root.id, event.coin_id, cast(CutoffEvidence, cutoff), units
                )
        except OwnershipHeld:
            quantities.clear()
            classification = "held"
    result = []
    for root in roots:
        previous = next((r for r in prior if r.portfolio_id == root.id), None)
        quantity = quantities.get(root.id)
        instant = cutoff.cutoff if cutoff else previous.cutoff if previous else revision.observed_at
        rule = cutoff.rule if cutoff else "unverified-no-eligibility"
        basis = "unit_epoch:" + str(units) if cutoff else "unverified"
        amount = quantity.quantity if quantity else Decimal(0)
        sequence = quantity.last_movement_sequence if quantity else 0
        facts = (revision.id, instant, rule, basis, units, sequence, amount, classification)
        if previous is not None and facts == (
            previous.revision_id,
            previous.cutoff,
            previous.cutoff_rule,
            previous.units_basis,
            previous.unit_epoch,
            previous.last_movement_sequence,
            previous.eligible_quantity,
            previous.state,
        ):
            result.append(_snapshot(previous))
            continue
        fingerprint = _digest(
            [
                root.id,
                root.user_id,
                revision.id,
                instant.isoformat(),
                rule,
                basis,
                str(amount),
                sequence,
                classification,
                previous.id if previous else None,
            ]
        )
        existing = StockDividendEntitlement(
            event_id=event_id,
            portfolio_id=root.id,
            user_id=root.user_id,
            revision_id=revision.id,
            cutoff=instant,
            cutoff_rule=rule,
            units_basis=basis,
            unit_epoch=units,
            last_movement_sequence=sequence,
            eligible_quantity=amount,
            state=classification,
            version=previous.version + 1 if previous else 1,
            supersedes_id=previous.id if previous else None,
            fingerprint=fingerprint,
        )
        db.add(existing)
        await db.flush()
        result.append(_snapshot(existing))
    if catalog is not None and not await _check_catalog_action(
        db, catalog, state=state if verified else None
    ):
        raise ActionHeld("monitor_unavailable")
    if (
        verified
        and cutoff is not None
        and (
            await persistent_action_holds(db, state.coin_id)
            or not await current_dividend_revision(
                db,
                revision,
                action,
                cutoff,
                state,
                await _clock(db),
                evidence=evidence,
                mapping=mapping,
                catalog=catalog,
                account=account,
                server=server,
            )
        )
    ):
        raise ActionHeld("dividend_proof_changed")
    if catalog is None:
        await _authority(db, evidence, account=account, server=server)
        await _guard(
            db,
            event.coin_id,
            cast(ProductAdmission, evidence),
            cast(StockMapping, mapping),
            calendar if verified else None,
            require_monitor=verified,
            expected_units=state.unit_epoch,
            expected_epoch=state.epoch,
            expected_monitor=state if verified else None,
        )
    return tuple(result)


@dataclass(frozen=True)
class DividendLaunchProof:
    event_id: int
    source_id: int
    provider_event_id: str
    account: str
    server: str
    coin_id: int
    provider_asset_id: str
    catalog_id: int | None
    listing_id: int | None
    revision_id: int
    revision_fingerprint: str
    observation_id: int
    admission_generation: int
    calendar_generation: int
    monitoring_epoch: int
    current_unit_epoch: int
    scope_key: str
    known_sweep_key: str
    effective_expiry: datetime
    cutoff: CutoffEvidence
    payable_date: date
    rate: Decimal


@dataclass(frozen=True)
class DividendLaunchEligibility:
    status: Literal["held", "forecast", "launch_excluded", "verified_empty", "verified"]
    reason: str
    payable_date: date | None = None
    cutoff: CutoffEvidence | None = None
    proof: DividendLaunchProof | None = None
    candidates: tuple[EntitlementSnapshot, ...] = ()


async def _launch_proof(
    db: AsyncSession,
    event_id: int,
    *,
    account: str,
    server: str,
    catalog: CatalogActionAuthority | None,
) -> tuple[DividendLaunchProof, NormalizedAction, bool] | None:
    event = await db.get(StockActionEvent, event_id, populate_existing=True)
    if event is None or event.current_revision_id is None:
        return None
    revision = await db.get(StockActionRevision, event.current_revision_id, populate_existing=True)
    state = await db.get(StockActionState, event.coin_id, populate_existing=True)
    if revision is None or state is None or state.valid_until is None:
        return None
    action = _action(revision)
    if action.event_type != "cash_dividend" or action.payable_date is None or action.rate is None:
        return None
    evidence: ProductAdmission | None = None
    mapping: StockMapping | None = None
    if catalog is None:
        evidence = await _authority(db, account=account, server=server)
        mapping = await _mapping(db, event.coin_id)
        calendar = await _load_admission(db, "calendar")
        exchange = mapping.listing_exchange
        asset = mapping.provider_asset_id
    else:
        if (account, server) != (catalog.binding.account, catalog.binding.server):
            return None
        calendar = catalog.calendar
        exchange = catalog.binding.listing_exchange
        asset = catalog.binding.provider_asset_id
    now = await _clock(db)
    cutoff = dividend_cutoff(
        action,
        exchange,
        now,
        calendar,
        account=account,
        server=server,
        catalog_symbol=catalog.ticker if catalog is not None else None,
    )
    if cutoff is None or asset is None:
        return None
    historical = cutoff.cutoff <= now
    if not await _verified_dividend_history(
        db,
        revision,
        action,
        cutoff,
        state,
        now,
        evidence=evidence,
        mapping=mapping,
        catalog=catalog,
        account=account,
        server=server,
        require_completed=True,
        historical=historical,
    ):
        return None
    source = await db.get(StockActionSource, revision.source_id)
    if source is None:
        return None
    review = _review_of_dividend(
        action,
        source.provider_event_id,
        now,
        evidence=evidence,
        mapping=mapping,
        catalog=catalog,
        account=account,
        server=server,
    )
    if review is None:
        return None

    marker = cast(dict[str, Any], state.staged_continuation)["last_completed"]
    sweep_key = cast(str, marker["known_sweep_key"])
    revision_current = revision.admission_generation == state.admission_generation and (
        catalog is None or _current_catalog_revision(revision, catalog)
    )
    direct = (
        revision_current
        and (review.evidence_ref, review.evidence_digest)
        == (action.dividend_evidence_ref, action.dividend_evidence_digest)
        and action.dividend_evidence_valid_until is not None
        and now < action.dividend_evidence_valid_until <= review.valid_until
    )
    observation_id = await _revision_observation(
        db, revision, state, known_sweep=None if direct else sweep_key
    )
    if observation_id is None:
        return None
    expiry = min(
        state.valid_until,
        cast(datetime, action.dividend_evidence_valid_until) if direct else review.valid_until,
    )
    return (
        DividendLaunchProof(
            event_id=event.id,
            source_id=source.id,
            provider_event_id=source.provider_event_id,
            account=account,
            server=server,
            coin_id=event.coin_id,
            provider_asset_id=asset,
            catalog_id=catalog.binding.catalog_id if catalog is not None else None,
            listing_id=catalog.binding.listing_id if catalog is not None else None,
            revision_id=revision.id,
            revision_fingerprint=revision.fingerprint,
            observation_id=observation_id,
            admission_generation=state.admission_generation,
            calendar_generation=cutoff.calendar_generation,
            monitoring_epoch=state.epoch,
            current_unit_epoch=state.unit_epoch,
            scope_key=marker["policy_key"],
            known_sweep_key=sweep_key,
            effective_expiry=expiry,
            cutoff=cutoff,
            payable_date=action.payable_date,
            rate=action.rate,
        ),
        action,
        historical,
    )


async def _launch_snapshots(
    db: AsyncSession, proof: DividendLaunchProof, action: NormalizedAction
) -> tuple[EntitlementSnapshot, ...] | None:
    units, proved = await _dividend_cutoff_units(db, proof.coin_id, action, proof.cutoff)
    if not proved:
        return None
    roots = set(
        (
            await db.scalars(
                select(Account.id).where(
                    Account.closed_at.is_(None),
                    or_(
                        exists().where(
                            StockOwnershipMovement.portfolio_id == Account.id,
                            StockOwnershipMovement.coin_id == proof.coin_id,
                        ),
                        exists().where(
                            Holding.portfolio_id == Account.id, Holding.coin_id == proof.coin_id
                        ),
                        exists().where(
                            StockDividendEntitlement.portfolio_id == Account.id,
                            StockDividendEntitlement.event_id == proof.event_id,
                        ),
                    ),
                )
            )
        ).all()
    )
    snapshots = await latest_verified_entitlements(db, proof.event_id)
    if roots != {snapshot.portfolio_id for snapshot in snapshots}:
        return None
    for snapshot in snapshots:
        quantity = await reconstruct_stock_quantity(
            db, snapshot.portfolio_id, proof.coin_id, proof.cutoff, units
        )
        if (
            snapshot.revision_id != proof.revision_id
            or snapshot.cutoff != proof.cutoff.cutoff
            or snapshot.cutoff_rule != proof.cutoff.rule
            or snapshot.units_basis != f"unit_epoch:{units}"
            or snapshot.unit_epoch != units
            or snapshot.eligible_quantity != quantity.quantity
            or snapshot.last_movement_sequence != quantity.last_movement_sequence
        ):
            return None
    return tuple(snapshot for snapshot in snapshots if snapshot.eligible_quantity > 0)


async def dividend_launch_eligibility(
    db: AsyncSession,
    event_id: int,
    *,
    launch_date: date | None,
    account: str = "birja",
    server: str = "birja",
    catalog: CatalogActionAuthority | None = None,
) -> DividendLaunchEligibility:
    """Project launch eligibility within a caller-owned transaction."""
    if type(launch_date) is not date:
        return DividendLaunchEligibility("held", "launch_date_required")
    event = await db.get(StockActionEvent, event_id, populate_existing=True)
    if event is None:
        return DividendLaunchEligibility("held", "unknown_event")
    try:
        await _action_gate(db, event.coin_id, catalog)
        await db.execute(
            text("SELECT public.lock_stock_portfolio_roots(:coin)"), {"coin": event.coin_id}
        )
        scope = {"account": account, "server": server}
        result = await _launch_proof(db, event_id, catalog=catalog, **scope)
        if result is None:
            return DividendLaunchEligibility("held", "source_proof_unavailable")
        proof, action, historical = result
        if not historical:
            return DividendLaunchEligibility(
                "forecast", "cutoff_future", proof.payable_date, proof.cutoff
            )
        if proof.payable_date < launch_date:
            return DividendLaunchEligibility(
                "launch_excluded", "payable_before_launch", proof.payable_date, proof.cutoff
            )
        candidates = await _launch_snapshots(db, proof, action)
        if candidates is None:
            return DividendLaunchEligibility(
                "held", "historical_snapshot_unavailable", proof.payable_date, proof.cutoff
            )
        latest = await _launch_proof(db, event_id, catalog=catalog, **scope)
        if latest is None or latest[0] != proof:
            return DividendLaunchEligibility(
                "held", "source_proof_changed", proof.payable_date, proof.cutoff
            )
    except ActionHeld, OwnershipHeld:
        return DividendLaunchEligibility("held", "scope_or_ownership_unavailable")
    return DividendLaunchEligibility(
        "verified" if candidates else "verified_empty",
        "eligible" if candidates else "no_eligible_shares",
        proof.payable_date,
        proof.cutoff,
        proof,
        candidates,
    )
