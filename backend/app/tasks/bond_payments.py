"""Bounded work discovery for the database-owned bond settlement routine."""

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.schema_contract import SchemaAdmissionError, require_schema

logger = logging.getLogger(__name__)
CHECK_INTERVAL_SECONDS = 60
TICK_TIMEOUT_SECONDS = 20
GROUP_TIMEOUT_SECONDS = 2
DEFAULT_PAGE_SIZE = 8
MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class BondPaymentKey:
    due_on: date
    issue_id: int
    portfolio_id: int


@dataclass
class BondPaymentCursor:
    after: BondPaymentKey | None = None


@dataclass(frozen=True)
class BondPaymentProgress:
    status: Literal["ok", "unavailable", "source_error"]
    attempted: int = 0
    posted: int = 0
    replayed: int = 0
    refused: int = 0
    unchanged: int = 0
    retried: int = 0


async def _candidate_page(
    engine: AsyncEngine, after: BondPaymentKey | None, page_size: int
) -> list[BondPaymentKey]:
    async with engine.connect() as conn:
        await require_schema(conn, consumer="bond_payment")
        candidates = await conn.execute(
            text("""
                SELECT due_on, issue_id, portfolio_id
                FROM public.bond_payment_candidates(:due_on, :issue, :portfolio, :limit)
            """),
            {
                "due_on": after.due_on if after else None,
                "issue": after.issue_id if after else None,
                "portfolio": after.portfolio_id if after else None,
                "limit": page_size,
            },
        )
        return [BondPaymentKey(*row) for row in candidates]


async def _apply_group(engine: AsyncEngine, key: BondPaymentKey) -> list[str]:
    async with asyncio.timeout(GROUP_TIMEOUT_SECONDS), engine.begin() as conn:
        result = await conn.execute(
            text("SELECT disposition FROM public.apply_bond_payments(:issue, :portfolio)"),
            {"issue": key.issue_id, "portfolio": key.portfolio_id},
        )
        return list(result.scalars())


async def run_bond_payment_cycle(
    engine: AsyncEngine,
    cursor: BondPaymentCursor,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> BondPaymentProgress:
    """Attempt a finite page, leaving eligibility and receipts to PostgreSQL."""
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError("invalid bond payment page size")
    outcomes: Counter[str] = Counter()
    attempted = 0
    status: Literal["ok", "unavailable", "source_error"] = "ok"
    try:
        async with asyncio.timeout(TICK_TIMEOUT_SECONDS):
            page = await _candidate_page(engine, cursor.after, page_size)
            for key in page:
                try:
                    outcomes.update(await _apply_group(engine, key))
                except Exception as exc:
                    outcomes["retry"] += 1
                    logger.warning("bond payment group will retry: %s", type(exc).__name__)
                # Cancellation leaves the interrupted group discoverable.
                attempted += 1
                cursor.after = key
            if len(page) < page_size:
                cursor.after = None
    except SchemaAdmissionError as exc:
        status = "unavailable"
        logger.debug("bond payment schema unavailable: %s", exc.reason)
    except Exception as exc:
        status = "source_error"
        logger.warning("bond payment sweep interrupted: %s", type(exc).__name__)
    progress = BondPaymentProgress(
        status=status,
        attempted=attempted,
        posted=outcomes["posted"],
        replayed=outcomes["replayed"],
        refused=outcomes["refused"],
        unchanged=outcomes["no_effect"],
        retried=outcomes["retry"],
    )
    if attempted:
        logger.info(
            "bond payment cycle: attempted=%d posted=%d replayed=%d "
            "refused=%d unchanged=%d retry=%d",
            attempted,
            progress.posted,
            progress.replayed,
            progress.refused,
            progress.unchanged,
            progress.retried,
        )
    return progress
