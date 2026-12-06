"""Committed, explicitly synthetic evidence for independent financial clients.

Only the owned disposable database is allowed. Financial behavior uses the
unchanged restricted SQL functions; cleanup runs after all clients finish.
"""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import SchedulerSettings
from app.services import dividends
from app.services.corporate_actions import _load_admission
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.stock_quotes import load_stock_catalog
from app.tasks.stock_actions import _featured_proof_key
from tests.stock_action_fixtures import (
    install_current_runtime_roles,
    synthetic_corruption,
    synthetic_opening,
    synthetic_portfolio_id,
)
from tests.stock_trade_fixtures import ownership, status_case, stock_trade_case  # noqa: F401
from tests.test_stock_action_migrations import event

__all__ = ["ownership", "status_case", "stock_trade_case", "dividend_case"]


def configured_posting(launch: date, **overrides) -> SchedulerSettings:
    return SchedulerSettings(
        **{
            "env": "test",
            "stock_actions_enabled": True,
            "stock_actions_coverage_start": "2026-01-01T00:00:00Z",
            "stock_dividend_posting_enabled": True,
            "stock_dividend_launch_date": launch,
            "alpaca_api_key": "synthetic-key",
            "alpaca_secret_key": "synthetic-secret",
            **overrides,
        }
    )


async def posting_settings(factory) -> SchedulerSettings:
    async with factory() as db:
        launch = await db.execute(text("SELECT launch_date FROM stock_dividend_launch_policy"))
        return configured_posting(launch.scalar_one())


async def require_owned(db):
    assert await db.scalar(
        text(
            "SELECT current_database()='birja_test' AND current_user='birja_test' "
            "AND rolsuper FROM pg_roles WHERE rolname=current_user"
        )
    ), "Committed financial fixture requires the guarded disposable test owner"


async def bind_synthetic_launch(db, launch_date: date) -> None:
    """Seed historical policy in an owned fixture, separate from the real binder tests."""
    await require_owned(db)
    await db.execute(
        text("""
            INSERT INTO public.stock_dividend_launch_policy(singleton,launch_date,bound_at)
            VALUES (true,:launch_date,:bound_at)
        """),
        {
            "launch_date": launch_date,
            "bound_at": datetime.combine(launch_date, time.min, ZoneInfo("America/New_York")),
        },
    )


async def complete_featured_dividend_fixture(db, event_id: int) -> None:
    """Retain reviewed source and completion rows for older featured ledger fixtures."""
    await require_owned(db)
    row = (
        await db.execute(
            text("""
                SELECT r.id AS revision_id, r.source_id, r.normalized_terms AS terms,
                       r.classification, r.observed_at, s.provider_event_id, e.coin_id,
                       i.provider_asset_id, i.listing_exchange, c.symbol,
                       a.epoch, a.coverage_start, a.covered_until,
                       g.generation, g.reviewed_at, g.valid_until, g.scope, g.allowed_fields,
                       (SELECT generation FROM stock_data_admissions WHERE product='calendar')
                         AS calendar_generation
                FROM stock_action_events e
                JOIN stock_action_revisions r ON r.id=e.current_revision_id
                JOIN stock_action_sources s ON s.id=r.source_id
                JOIN stock_action_state a ON a.coin_id=e.coin_id
                JOIN stock_instruments i ON i.coin_id=e.coin_id
                JOIN coins c ON c.id=e.coin_id
                JOIN stock_data_admissions g ON g.product='actions'
                WHERE e.id=:event_id
            """),
            {"event_id": event_id},
        )
    ).one()
    if row.classification != "supported_dividend":
        return
    cutoff = await db.scalar(
        text("SELECT opens_at FROM public.stock_sessions WHERE exchange=:e AND session_date=:day"),
        {"e": row.listing_exchange, "day": date.fromisoformat(row.terms["ex_date"])},
    )
    assert cutoff is not None
    now = await db.scalar(text("SELECT clock_timestamp()"))
    asset = row.provider_asset_id or f"synthetic-dividend-asset-{row.coin_id}"
    if row.provider_asset_id is None:
        await db.execute(
            text("""UPDATE stock_instruments SET provider_asset_id=:asset,
              provider_verified_at=:verified WHERE coin_id=:coin"""),
            {"asset": asset, "verified": now, "coin": row.coin_id},
        )
    reviewed = {
        **{
            key: row.terms[key]
            for key in (
                "currency",
                "subtype",
                "foreign",
                "special",
                "due_bills",
                "ex_date",
                "record_date",
                "payable_date",
            )
        },
        "rate": format(Decimal(row.terms["rate"]), "f"),
        "provider_event_id": row.provider_event_id,
        "provider_asset_id": asset,
        "symbol": row.symbol,
        "exchange": "XNAS" if row.listing_exchange == "NASDAQ" else "XNYS",
        "process_date": row.terms.get("process_date", row.terms["ex_date"]),
        "source": "issuer_exchange",
        "evidence_ref": "synthetic-dividend-cash-proof",
        "evidence_digest": "a3" * 32,
        "reviewed_at": row.reviewed_at.isoformat(),
        "valid_until": row.valid_until.isoformat(),
    }
    terms = {
        **row.terms,
        "coin_id": row.coin_id,
        "provider_asset_id": asset,
        "symbol": row.symbol,
        "process_date": reviewed["process_date"],
        "dividend_evidence_ref": reviewed["evidence_ref"],
        "dividend_evidence_digest": reviewed["evidence_digest"],
        "dividend_evidence_valid_until": reviewed["valid_until"],
    }
    await db.execute(
        text("""UPDATE stock_action_revisions SET normalized_terms=CAST(:terms AS jsonb),
          verified_cutoff=:cutoff WHERE id=:revision"""),
        {"terms": json.dumps(terms), "cutoff": cutoff, "revision": row.revision_id},
    )
    reviews = [
        prior
        for prior in row.scope.get("dividend_evidence", [])
        if prior["provider_event_id"] != row.provider_event_id
    ]
    await db.execute(
        text("""UPDATE stock_data_admissions SET scope=CAST(:scope AS jsonb),
          allowed_fields=CAST(:fields AS jsonb) WHERE product='actions'"""),
        {
            "scope": json.dumps({**row.scope, "dividend_evidence": [*reviews, reviewed]}),
            "fields": json.dumps(sorted(set(row.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS)),
        },
    )
    connection = await db.connection() if isinstance(db, AsyncSession) else db
    async with AsyncSession(bind=connection) as reader:
        authority = {}
        for product in ("actions", "calendar", "reference"):
            grant = await _load_admission(reader, product)
            assert grant is not None
            authority[product] = grant
        scope_key = _featured_proof_key(
            authority,
            await load_stock_catalog(reader),
            {"account": row.scope["account"], "server": row.scope["server"]},
            row.coverage_start,
            31,
        )
    sweep_key = "c9" * 32
    checked = now.isoformat()
    start = row.coverage_start.isoformat()
    end = row.covered_until.isoformat()
    marker = {
        "state_epoch": row.epoch,
        "policy_key": scope_key,
        "last_completed": {
            "policy_key": scope_key,
            "known_sweep_key": sweep_key,
            "calendar_generation": row.calendar_generation,
            "segment_days": 31,
            "start": start,
            "end": end,
            "checked_at": checked,
            "replay": {
                "start": start,
                "terminal_start": start,
                "end": end,
                "target": end,
                "reason": "historical_until_close",
            },
        },
    }
    await db.execute(
        text("""INSERT INTO stock_action_observations(event_id,revision_id,source_id,
          admission_generation,source_kind,observed_at,cycle_id)
          VALUES (:event,:revision,:source,:generation,'rest',:checked,:sweep_key)"""),
        {
            "event": event_id,
            "revision": row.revision_id,
            "source": row.source_id,
            "generation": row.generation,
            "checked": now,
            "sweep_key": sweep_key,
        },
    )
    await db.execute(
        text("""UPDATE stock_action_state
          SET checked_at=:checked,staged_continuation=CAST(:stage AS jsonb) WHERE coin_id=:coin"""),
        {"checked": now, "stage": json.dumps(marker), "coin": row.coin_id},
    )


@pytest_asyncio.fixture
async def dividend_case(stock_trade_case, engine, request):
    factory, cid, uid, now = stock_trade_case
    scheduled = getattr(request, "param", None)
    async with engine.begin() as conn:
        await install_current_runtime_roles(conn)
    ids = None
    try:
        async with factory.begin() as db:
            root = await synthetic_portfolio_id(db, uid)
            eid, _, rid = await event(db, cid)
            terms = {
                "event_type": "cash_dividend",
                "currency": "USD",
                "subtype": "ordinary",
                "foreign": False,
                "special": False,
                "due_bills": False,
                "identity_verified": True,
                "dates_verified": True,
                "cancelled": False,
                "identity_changed": False,
                "rate": "0.5",
                "symbol": "AAPL",
                "ex_date": str(now.date() - timedelta(days=3)),
                "record_date": str(now.date() - timedelta(days=2)),
                "payable_date": str(
                    now.date() + timedelta(days=2 if scheduled == "future" else -1)
                ),
            }
            cutoff = await db.scalar(
                text(
                    "SELECT opens_at FROM stock_sessions WHERE exchange='NASDAQ' "
                    "AND session_date=:d"
                ),
                {"d": now.date() - timedelta(days=3)},
            )
            assert cutoff is not None
            quantity = getattr(request.node, "callspec", None)
            quantity = Decimal(quantity.params.get("quantity", 2)) if quantity else Decimal(2)
            if quantity:
                await synthetic_opening(
                    db, cid, uid, cutoff - timedelta(days=1), quantity=quantity, basis=Decimal(20)
                )
            await db.execute(
                text(
                    "UPDATE stock_action_revisions SET classification='supported_dividend',"
                    "admission_generation=4,normalized_terms=CAST(:t AS jsonb),"
                    "verified_cutoff=NULL WHERE id=:r"
                ),
                {"t": json.dumps(terms), "r": rid},
            )
            ent = await db.scalar(
                text(
                    "INSERT INTO stock_dividend_entitlements"
                    "(event_id,portfolio_id,user_id,revision_id,cutoff,"
                    "cutoff_rule,units_basis,unit_epoch,last_movement_sequence,eligible_quantity,"
                    "state,version,fingerprint) VALUES (:e,:p,:u,:r,:cutoff,"
                    "'exclusive-regular-session-open','unit_epoch:0',0,:seq,:q,'eligible',1,"
                    "repeat('b',64)) RETURNING id"
                ),
                {
                    "e": eid,
                    "p": root,
                    "u": uid,
                    "r": rid,
                    "cutoff": cutoff,
                    "seq": 1 if quantity else 0,
                    "q": quantity,
                },
            )
            await db.execute(
                text(
                    "UPDATE stock_action_state SET journal_start_at=:j,complete_from=:j,"
                    "coverage_start=:j,covered_until=clock_timestamp() WHERE coin_id=:c"
                ),
                {"j": cutoff - timedelta(days=1), "c": cid},
            )
            await db.execute(text("UPDATE accounts SET cash=100 WHERE user_id=:u"), {"u": uid})
            ids = {
                "event_id": eid,
                "coin_id": cid,
                "user_id": uid,
                "portfolio_id": root,
                "revision_id": rid,
                "revision_fingerprint": "a" * 64,
                "entitlement_id": ent,
                "entitlement_fingerprint": "b" * 64,
            }
            launch = now.date() if scheduled else date.fromisoformat(terms["payable_date"])
            await bind_synthetic_launch(db, launch)
            await complete_featured_dividend_fixture(db, eid)
        yield factory, ids
    finally:
        async with factory.begin() as db:
            await require_owned(db)
            await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            await db.execute(text("TRUNCATE public.stock_dividend_launch_policy"))
            for table in ("stock_dividend_decisions", "stock_dividend_payments"):
                async with synthetic_corruption(db, table, trigger="stock_dividend_immutable"):
                    await db.execute(
                        text(f"DELETE FROM public.{table} WHERE user_id=:u"),  # noqa: S608 - fixed tuple
                        {"u": uid},
                    )
            if ids is not None:
                await db.execute(
                    text("DELETE FROM stock_action_resolutions WHERE event_id=:event_id"), ids
                )
                async with synthetic_corruption(
                    db, "stock_dividend_entitlements", trigger="portfolio_association_only"
                ):
                    await db.execute(
                        text("DELETE FROM stock_dividend_entitlements WHERE event_id=:event_id"),
                        ids,
                    )


@asynccontextmanager
async def scheduler(factory):
    async with factory.kw["bind"].connect() as conn:
        pid = await conn.scalar(text("SELECT pg_backend_pid()"))
        await conn.execute(text("SET ROLE birja_scheduler"))
        await conn.commit()
        try:
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                db.info["pid"] = pid
                yield db
        finally:
            await conn.rollback()
            await conn.execute(text("RESET ROLE"))
            await conn.commit()


async def process(factory, ids):
    async with scheduler(factory) as db:
        return await dividends.process_dividend(db, **work(ids))


def work(ids):
    return {
        "event_id": ids["event_id"],
        "portfolio_id": ids["portfolio_id"],
        "entitlement_id": ids["entitlement_id"],
        "expected_revision_fingerprint": ids["revision_fingerprint"],
        "expected_entitlement_fingerprint": ids["entitlement_fingerprint"],
    }


async def hold(factory, payment, fingerprint):
    async with factory() as db:
        root = (
            await db.execute(
                text("SELECT portfolio_id FROM stock_dividend_payments WHERE id=:p"), {"p": payment}
            )
        ).scalar_one()
    async with scheduler(factory) as db:
        return await dividends.record_dividend_hold(
            db, portfolio_id=root, payment_id=payment, expected_revision_fingerprint=fingerprint
        )


async def successor(
    conn, ids, *, rate="0.75", payable_date=None, classification="supported_dividend", eligible=True
):
    """Append current-root synthetic evidence; accounting remains actual restricted SQL."""
    fp = (
        await conn.execute(text("SELECT encode(sha256(gen_random_uuid()::text::bytea),'hex')"))
    ).scalar_one()
    rid = (
        await conn.execute(
            text("""INSERT INTO stock_action_revisions(event_id,source_id,
      ordinal,fingerprint,mutation_kind,observed_at,admission_generation,normalized_terms,
      classification,reason,verified_cutoff)
      SELECT event_id,source_id,ordinal+1,:fp,'snapshot',clock_timestamp(),admission_generation,
      normalized_terms || CAST(:changes AS jsonb),:classification,'fixture',
      NULL FROM stock_action_revisions WHERE id=:revision_id RETURNING id"""),
            {
                **ids,
                "fp": fp,
                "changes": json.dumps(
                    {
                        "rate": rate,
                        **({"payable_date": payable_date.isoformat()} if payable_date else {}),
                    }
                ),
                "classification": classification,
            },
        )
    ).scalar_one()
    await conn.execute(
        text("UPDATE stock_action_events SET current_revision_id=:r WHERE id=:event_id"),
        {**ids, "r": rid},
    )
    await conn.execute(
        text("UPDATE stock_action_state SET epoch=epoch+1 WHERE coin_id=:coin_id"), ids
    )
    await complete_featured_dividend_fixture(conn, ids["event_id"])
    new = {**ids, "revision_id": rid, "revision_fingerprint": fp}
    if eligible:
        efp = (
            await conn.execute(text("SELECT encode(sha256(gen_random_uuid()::text::bytea),'hex')"))
        ).scalar_one()
        eid = (
            await conn.execute(
                text("""INSERT INTO stock_dividend_entitlements(event_id,portfolio_id,user_id,
          revision_id,cutoff,cutoff_rule,units_basis,unit_epoch,last_movement_sequence,
          eligible_quantity,state,version,supersedes_id,fingerprint)
          SELECT event_id,portfolio_id,user_id,:r,cutoff,cutoff_rule,units_basis,unit_epoch,
          last_movement_sequence,
          eligible_quantity,'eligible',version+1,id,:f FROM stock_dividend_entitlements
          WHERE id=:entitlement_id RETURNING id"""),
                {**ids, "r": rid, "f": efp},
            )
        ).scalar_one()
        new.update(entitlement_id=eid, entitlement_fingerprint=efp)
    return new


async def revise(factory, ids, **changes):
    async with factory.begin() as db:
        return await successor(db, ids, **changes)


async def books(factory, uid):
    async with factory() as db:
        cash = await db.scalar(text("SELECT cash FROM accounts WHERE user_id=:u"), {"u": uid})
        rows = []
        for table in ("stock_dividend_payments", "stock_dividend_decisions", "trades"):
            rows.append(
                (
                    await db.execute(
                        text(
                            f"SELECT to_jsonb(t) FROM public.{table} t "  # noqa: S608 - fixed tuple
                            "WHERE user_id=:u ORDER BY id"
                        ),
                        {"u": uid},
                    )
                )
                .scalars()
                .all()
            )
        return cash, rows


async def waiting(factory, pid, task):
    async with asyncio.timeout(5):
        while True:
            if task.done():
                await task
                raise AssertionError("Client completed before its actual PostgreSQL wait")
            async with factory() as db:
                if await db.scalar(text("SELECT cardinality(pg_blocking_pids(:p))"), {"p": pid}):
                    return
            await asyncio.sleep(0.01)
