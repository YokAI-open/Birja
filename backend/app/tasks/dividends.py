"""Bounded retained-row work; SQL alone owns financial authority and dedup.

Progress cursors are disposable scheduling hints, never accounting state. A
restart scans retained work again and the SQL boundary returns saved results.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date
from itertools import zip_longest

from sqlalchemy import BigInteger, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import SchedulerSettings
from app.services.dividends import DividendRefused, process_dividend, record_dividend_hold
from app.tasks.scheduler import CycleResult
from app.tasks.stock_dividend_activation import read_activation

logger = logging.getLogger(__name__)
MAX_CANDIDATES = 100
CYCLE_SECONDS = 40


@dataclass
class DividendCursor:
    verified: int = 0
    anchors: int = 0


# Both sources are durable rows. Never join the anchor path to an eligible
# snapshot: a cancelled replacement may deliberately have no such snapshot.
VERIFIED = """SELECT en.id AS key,en.portfolio_id,en.event_id,en.id AS entitlement_id,
 r.fingerprint AS revision_fingerprint,en.fingerprint AS entitlement_fingerprint
 FROM public.stock_dividend_entitlements en
 JOIN public.accounts ac ON (ac.id,ac.user_id)=(en.portfolio_id,en.user_id)
 JOIN public.stock_action_events e ON e.id=en.event_id
 JOIN public.stock_action_revisions r ON r.id=e.current_revision_id
 LEFT JOIN public.stock_data_admissions calendar ON calendar.product='calendar'
 WHERE en.id>:after AND ac.closed_at IS NULL AND en.revision_id=r.id AND en.state='eligible'
 AND (:owner=0 OR en.user_id=:owner)
 AND r.classification='supported_dividend'
 AND coalesce(r.normalized_terms->>'ex_date' BETWEEN
   calendar.calendar->>'coverage_start' AND calendar.calendar->>'coverage_end',true)
 AND (en.eligible_quantity>0 OR EXISTS(SELECT FROM public.stock_dividend_payments p
   WHERE (p.event_id,p.portfolio_id,p.user_id)=(en.event_id,en.portfolio_id,en.user_id)))
 AND r.normalized_terms->>'payable_date' BETWEEN to_char(CAST(:launch AS date),'YYYY-MM-DD') AND
 to_char(clock_timestamp() AT TIME ZONE 'America/New_York','YYYY-MM-DD')
 AND NOT EXISTS(SELECT FROM public.stock_dividend_entitlements newer
 WHERE newer.event_id=en.event_id AND newer.portfolio_id=en.portfolio_id
 AND newer.user_id=en.user_id
 AND (newer.version,newer.id)>(en.version,en.id))
 ORDER BY en.id LIMIT :cap"""

ANCHORS = """SELECT p.id AS key,p.portfolio_id,p.id AS payment_id,
 r.fingerprint AS revision_fingerprint
 FROM public.stock_dividend_payments p
 JOIN public.accounts ac ON (ac.id,ac.user_id)=(p.portfolio_id,p.user_id)
 JOIN public.stock_action_events e ON e.id=p.event_id
 JOIN public.stock_action_revisions r ON r.id=e.current_revision_id
 LEFT JOIN public.stock_data_admissions calendar ON calendar.product='calendar'
 JOIN public.stock_action_state st ON st.coin_id=p.coin_id
 LEFT JOIN LATERAL (
   SELECT id,revision_id,state FROM public.stock_dividend_entitlements en
   WHERE (en.event_id,en.portfolio_id,en.user_id)=(p.event_id,p.portfolio_id,p.user_id)
   ORDER BY en.version DESC,en.id DESC LIMIT 1
 ) latest ON true
 WHERE p.id>:after AND ac.closed_at IS NULL AND (:owner=0 OR p.user_id=:owner)
 AND p.payable_date BETWEEN :launch AND (clock_timestamp() AT TIME ZONE 'America/New_York')::date
 AND (
 r.classification<>'supported_dividend' OR st.health<>'current'
 OR st.valid_until IS NULL OR st.valid_until<=clock_timestamp()
 OR (r.fingerprint<>p.revision_fingerprint AND (
   r.normalized_terms->>'payable_date'<to_char(CAST(:launch AS date),'YYYY-MM-DD')
   OR NOT coalesce(r.normalized_terms->>'ex_date' BETWEEN
     calendar.calendar->>'coverage_start' AND calendar.calendar->>'coverage_end',true))
   AND NOT EXISTS(SELECT FROM public.stock_dividend_decisions d
     WHERE (d.payment_id,d.portfolio_id,d.user_id)=(p.id,p.portfolio_id,p.user_id)
     AND d.revision_fingerprint=r.fingerprint AND d.entitlement_id=latest.id
     AND d.outcome IN ('applied','verified_no_change')))
 OR latest.revision_id IS DISTINCT FROM r.id OR latest.state IS DISTINCT FROM 'eligible'
 OR EXISTS(SELECT FROM public.stock_action_events held
   WHERE held.coin_id=p.coin_id AND (
     EXISTS(SELECT FROM public.stock_action_revisions hr WHERE hr.event_id=held.id
       AND hr.classification NOT IN ('supported_dividend','supported_forward_split'))
     OR EXISTS(SELECT FROM public.stock_action_observations ob
       WHERE ob.event_id=held.id AND ob.source_kind='missing_or_uncertain'))))
 ORDER BY p.id LIMIT :cap"""


async def _page(
    db: AsyncSession, statement: str, after: int, launch: date, owner: int
) -> list[dict[str, int | str]]:
    query = text(statement).bindparams(bindparam("owner", type_=BigInteger))
    params = {"after": after, "cap": MAX_CANDIDATES // 2, "launch": launch, "owner": owner}
    rows = (await db.execute(query, params)).mappings().all()
    if not rows and after:
        rows = (await db.execute(query, {**params, "after": 0})).mappings().all()
    return [dict(row) for row in rows]


async def run_dividend_cycle(
    *,
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: SchedulerSettings,
    cursor: DividendCursor | None = None,
) -> CycleResult:
    if (
        getattr(settings, "stock_dividend_posting_enabled", False) is not True
        or not settings.stock_actions_enabled
    ):
        return CycleResult("ok")
    cursor = cursor if cursor is not None else DividendCursor()
    accepted = rejected = 0
    try:
        async with asyncio.timeout(CYCLE_SECONDS):
            async with sessionmaker() as db:
                activation = await read_activation(await db.connection(), settings)
                launch = activation.bound_date
                if activation.status != "ready" or launch is None:
                    logger.warning("dividend cycle blocked: %s", activation.status)
                    return CycleResult("source_error")
                owner = settings.stock_data_owner_id
                verified = await _page(db, VERIFIED, cursor.verified, launch, owner)
                anchors = await _page(db, ANCHORS, cursor.anchors, launch, owner)
            for target, anchor in zip_longest(verified, anchors):
                for candidate, held in ((target, False), (anchor, True)):
                    if candidate is None:
                        continue
                    key = int(candidate["key"])
                    # Advance before attempting, including a refused/timeout item;
                    # a held first owner cannot starve later retained owners.
                    if held:
                        cursor.anchors = key
                    else:
                        cursor.verified = key
                    try:
                        async with sessionmaker() as db:
                            if held:
                                await record_dividend_hold(
                                    db,
                                    portfolio_id=int(candidate["portfolio_id"]),
                                    payment_id=int(candidate["payment_id"]),
                                    expected_revision_fingerprint=str(
                                        candidate["revision_fingerprint"]
                                    ),
                                )
                            else:
                                await process_dividend(
                                    db,
                                    portfolio_id=int(candidate["portfolio_id"]),
                                    event_id=int(candidate["event_id"]),
                                    entitlement_id=int(candidate["entitlement_id"]),
                                    expected_revision_fingerprint=str(
                                        candidate["revision_fingerprint"]
                                    ),
                                    expected_entitlement_fingerprint=str(
                                        candidate["entitlement_fingerprint"]
                                    ),
                                )
                        accepted += 1
                    except DividendRefused:
                        # A target may close after discovery. The service/SQL
                        # rechecks it; retained lifecycle interpretation needs no
                        # skip row and never appends to frozen financial History.
                        rejected += 1
        return CycleResult("ok", accepted, rejected)
    except Exception:
        logger.warning("dividend cycle failed: cycle_unavailable")
        return CycleResult("source_error", accepted, rejected)
