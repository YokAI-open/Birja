"""Official dated schedules and synthetic operator authority, never real permission.

2026 dates: https://www.nyse.com/trade/hours-calendars and
https://www.nasdaq.com/market-activity/stock-market-holiday-schedule.
"""

import hashlib
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.models.stock import StockDataAdmission
from app.services import stock_sessions
from app.services.stock_admission import ProductAdmission
from app.services.stock_catalog_publish import CatalogPublishError
from app.services.stock_quote_rules import ValidatedStockQuote
from app.services.stock_sessions import (
    build_sessions,
    discovery_eligibility,
    load_sessions,
    persist_sessions,
    scheduled_reopening,
    session_at,
)
from app.tasks import stock_calendar_renew
from tests.test_migrations import test_migration_url as migration_url
from tests.test_stock_admission import admitted


@pytest.mark.parametrize("unusable", [False, True])
def test_display_schedule_fails_quietly_without_calendar_bounds(monkeypatch, unusable):
    def bounds(*_args):
        if unusable:
            raise ValueError("calendar bounds cannot be calculated")
        return ()

    now = datetime(2026, 11, 24, 13, tzinfo=UTC)
    monkeypatch.setattr(stock_sessions, "_calendar_bounds", bounds)
    assert scheduled_reopening("NASDAQ", now) is None
    assert scheduled_reopening("Unknown", now) is None


def evidence(now: datetime):
    return replace(
        admitted("calendar"),
        reviewed_at=now - timedelta(hours=1),
        valid_from=now - timedelta(hours=2),
        valid_until=now + timedelta(hours=8),
        calendar={
            "exchanges": ["XNYS", "XNAS"],
            "version": "exchange-calendars-4.13.2/official-2026",
            "sources": [
                "https://www.nyse.com/trade/hours-calendars",
                "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule",
            ],
            "review_valid_until": (now + timedelta(hours=8)).isoformat(),
            "coverage_start": ((now - timedelta(hours=1)).date() - timedelta(days=45)).isoformat(),
            "coverage_end": ((now - timedelta(hours=1)).date() + timedelta(days=90)).isoformat(),
            "overrides": [],
        },
    )


NOW = datetime(2026, 11, 10, 15, tzinfo=UTC)


@pytest.mark.parametrize("exchange", ["NYSE", "NASDAQ"])
@pytest.mark.parametrize(
    "stamp,state",
    [
        ("2026-11-10T14:29:59+00:00", "closed"),
        ("2026-11-10T14:30:00+00:00", "open"),
        ("2026-11-10T20:59:59+00:00", "open"),
        ("2026-11-10T21:00:00+00:00", "closed"),
        ("2026-11-26T16:00:00+00:00", "closed"),
        ("2026-11-27T17:59:59+00:00", "open"),
        ("2026-11-27T18:00:00+00:00", "closed"),
        ("2026-11-28T16:00:00+00:00", "closed"),
    ],
)
def test_current_and_next_verified_session(exchange: str, stamp: str, state: str) -> None:
    now = datetime.fromisoformat(stamp)
    authority = evidence(now)
    rows = build_sessions(now, authority)
    assert len(rows) == 272
    result = session_at(exchange, now, rows, authority)
    assert result.state == state
    assert result.current is not None
    assert result.next_session is not None
    assert result.next_session.opens_at > now
    assert result.valid_until == now + timedelta(hours=8)
    assert result.executable is False


@pytest.mark.parametrize(
    "day,hour", [("2026-03-06", 14), ("2026-03-09", 13), ("2026-10-30", 13), ("2026-11-02", 14)]
)
def test_dst_is_exchange_local(day: str, hour: int) -> None:
    now = datetime.fromisoformat(day + "T15:00:00+00:00")
    authority = evidence(now)
    result = session_at("NYSE", now, build_sessions(now, authority), authority)
    assert result.state == "open"
    assert result.current.opens_at.hour == hour


def test_generation_replacement_never_reuses_old_rows() -> None:
    authority = evidence(NOW)
    rows = build_sessions(NOW, authority)
    assert session_at("NYSE", NOW, rows, authority).state == "open"
    newer = replace(authority, generation=authority.generation + 1)
    assert session_at("NYSE", NOW, rows, newer).state == "unknown"
    assert session_at("NYSE", NOW, build_sessions(NOW, newer), newer).state == "open"
    forged = [replace(row, calendar_admission_generation=99) for row in rows]
    assert session_at("NYSE", NOW, forged, authority).state == "unknown"
    assert session_at("NYSE", NOW, build_sessions(NOW, authority), authority).state == "open"


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "expired_review",
        "old_review",
        "expired_coverage",
        "revoked",
        "no_next",
        "duplicate",
        "missing_today",
        "forged_bounds",
    ],
)
def test_uncertain_authority_or_rows_are_unknown(problem: str) -> None:
    authority = evidence(NOW)
    rows = build_sessions(NOW, authority)
    if problem == "missing":
        authority = None
    elif problem == "expired_review":
        authority = replace(
            authority, calendar={**authority.calendar, "review_valid_until": NOW.isoformat()}
        )
    elif problem == "old_review":
        authority = replace(authority, reviewed_at=NOW - timedelta(hours=25))
    elif problem == "expired_coverage":
        authority = replace(
            authority, calendar={**authority.calendar, "coverage_end": "2026-11-09"}
        )
    elif problem == "revoked":
        authority = replace(authority, state="revoked")
    elif problem == "no_next":
        rows = [row for row in rows if row.session_date <= NOW.date()]
    elif problem == "duplicate":
        rows = rows + rows
    elif problem == "missing_today":
        rows = [row for row in rows if row.session_date != NOW.date()]
    else:
        rows = [
            replace(row, closes_at=row.closes_at + timedelta(minutes=1)) if row.closes_at else row
            for row in rows
        ]
    assert session_at("NYSE", NOW, rows, authority).state == "unknown"


@pytest.mark.parametrize("state", ["closed", "shortened"])
def test_migrator_override_requires_new_matching_derived_rows(state: str) -> None:
    now = NOW.replace(hour=19)
    authority = evidence(now)
    old = build_sessions(now, authority)
    override = {
        "exchange": "XNYS",
        "date": "2026-11-10",
        "state": state,
        "source": "https://www.nyse.com/trade/hours-calendars",
    }
    if state == "shortened":
        override.update(opens_at="2026-11-10T14:30:00+00:00", closes_at="2026-11-10T18:00:00+00:00")
    changed = replace(
        authority, generation=5, calendar={**authority.calendar, "overrides": [override]}
    )
    assert session_at("NYSE", now, old, changed).state == "unknown"
    forged = [replace(row, calendar_admission_generation=5) for row in old]
    assert session_at("NYSE", now, forged, changed).state == "unknown"
    refreshed = build_sessions(now, changed)
    result = session_at("NYSE", now, refreshed, changed)
    assert result.state == "closed"
    assert result.executable is False
    assert session_at("NASDAQ", now, refreshed, changed).state == "open"


def test_scheduler_rows_cannot_supply_missing_authority() -> None:
    rows = build_sessions(NOW, evidence(NOW))
    assert rows
    assert all(not hasattr(row, "review_valid_until") for row in rows)
    assert session_at("NYSE", NOW, rows, None).state == "unknown"
    assert build_sessions(NOW, None) == []
    assert session_at("OTC", NOW, rows, evidence(NOW)).state == "unknown"
    assert session_at("NYSE", NOW.replace(tzinfo=None), rows, evidence(NOW)).state == "unknown"


def test_independent_quote_status_actions_never_enable_stock_execution() -> None:
    authority = evidence(NOW)
    session = session_at("NYSE", NOW, build_sessions(NOW, authority), authority)
    quote = ValidatedStockQuote(
        1, "JPM", Decimal("100"), Decimal("102"), Decimal("101"), NOW, NOW, NOW.date(), 4
    )
    result = discovery_eligibility(session, quote, NOW)
    assert result.calendar == "open"
    assert result.quote_valid
    assert result.status == result.actions == "unknown"
    assert not result.executable
    yesterday = replace(
        quote, event_at=NOW - timedelta(days=1), session_date=NOW.date() - timedelta(days=1)
    )
    assert not discovery_eligibility(session, yesterday, NOW).quote_valid
    assert not discovery_eligibility(
        session, replace(quote, event_at=NOW - timedelta(seconds=120)), NOW
    ).quote_valid
    assert not discovery_eligibility(session, None, NOW).quote_valid
    assert not discovery_eligibility(
        session, quote, NOW, status="normal", actions="clear"
    ).executable


@pytest.mark.parametrize("day,close", [("2026-11-15", "18:00"), ("2026-11-27", "19:00")])
def test_shortened_override_cannot_invent_or_extend_official_session(day: str, close: str) -> None:
    authority = evidence(NOW)
    override = {
        "exchange": "XNYS",
        "date": day,
        "state": "shortened",
        "opens_at": day + "T14:30:00+00:00",
        "closes_at": day + "T" + close + ":00+00:00",
        "source": "https://www.nyse.com/trade/hours-calendars",
    }
    changed = replace(authority, calendar={**authority.calendar, "overrides": [override]})
    assert build_sessions(NOW, changed) == []


def test_missing_intervening_derived_date_cannot_skip_next_session() -> None:
    now = NOW.replace(hour=22)
    authority = evidence(now)
    rows = [
        row
        for row in build_sessions(now, authority)
        if row.session_date.isoformat() != "2026-11-11"
    ]
    assert session_at("NYSE", now, rows, authority).state == "unknown"


async def test_exact_persist_load_refresh_and_committed_authority_replacement(
    engine: AsyncEngine, clean_stock_discovery: None
) -> None:
    now = datetime.now(UTC)
    authority = evidence(now)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(StockDataAdmission(**asdict(authority)))
        await db.commit()
        rows = build_sessions(now, authority)
        assert await persist_sessions(db, rows, authority, now) == 272
        await db.commit()
        assert authority.reviewed_at is not None
        ordered = sorted(rows, key=lambda row: (row.exchange, row.session_date))
        # A review from the previous UTC day persists the whole reviewed window.
        # Reading the following day excludes its oldest date for both venues.
        assert await load_sessions(db, authority.reviewed_at) == ordered
        assert await load_sessions(db, authority.reviewed_at + timedelta(days=1)) == [
            row for row in ordered if row.session_date > row.coverage_start
        ]
        loaded = await load_sessions(db, now)
        assert await persist_sessions(db, rows, authority, now) == 272
        await db.commit()
        changed = replace(authority, generation=5)
        async with factory() as admin:
            await admin.execute(
                update(StockDataAdmission)
                .where(StockDataAdmission.product == "calendar")
                .values(generation=5)
            )
            await admin.commit()
        assert await persist_sessions(db, rows, authority, now) == 0
        assert session_at("NYSE", now, loaded, changed).state == "unknown"
        new_rows = build_sessions(now, changed)
        assert await persist_sessions(db, new_rows, changed, now) == 272
        await db.commit()
        refreshed = await load_sessions(db, now)
        assert session_at("NYSE", now, refreshed, changed).state != "unknown"
        stored = (
            await db.execute(
                select(StockDataAdmission).where(StockDataAdmission.product == "calendar")
            )
        ).scalar_one()
        assert stored.reviewed_at == authority.reviewed_at
        assert stored.calendar == authority.calendar


async def test_persist_rejects_forged_rows_and_expired_database_review(
    engine: AsyncEngine, clean_stock_discovery: None
) -> None:
    now = datetime.now(UTC)
    earlier = now - timedelta(hours=9)
    authority = evidence(earlier)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(StockDataAdmission(**asdict(authority)))
        await db.commit()
        rows = build_sessions(earlier, authority)
        assert rows
        assert await persist_sessions(db, rows, authority, earlier) == 0
        fresh = evidence(now)
        assert await persist_sessions(db, rows[:-1], fresh, now) == 0
        fresh_rows = build_sessions(now, fresh)
        assert (
            await persist_sessions(db, fresh_rows, replace(fresh, retention_allowed=False), now)
            == 0
        )
        assert await load_sessions(db, now) == []
        assert await load_sessions(db, now.replace(tzinfo=None)) == []


def _calendar_files(
    path: Path,
    now: datetime,
    prior: ProductAdmission | None = None,
) -> tuple[dict, tuple[Path, Path, Path]]:
    candidate = replace(
        evidence(now),
        generation=prior.generation + 1 if prior else 1,
        reviewed_at=now,
        calendar={
            **evidence(now).calendar,
            "coverage_start": (now.date() - timedelta(days=45)).isoformat(),
            "coverage_end": (now.date() + timedelta(days=90)).isoformat(),
        },
    )
    packet_path, nyse, nasdaq = [
        path / name for name in ("packet.json", "nyse.html", "nasdaq.html")
    ]
    source_records = []
    for exchange, file in (("XNYS", nyse), ("XNAS", nasdaq)):
        raw = f"synthetic reviewed exchange schedule {exchange}".encode()
        file.write_bytes(raw)
        file.chmod(0o600)
        source_records.append(
            {
                "exchange": exchange,
                "url": stock_calendar_renew._OFFICIAL_URLS[exchange],
                "checked_at": (now - timedelta(minutes=1)).isoformat(),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "reference": f"synthetic retained review {exchange}",
            }
        )
    packet = {
        "version": 1,
        "expected_generation": prior.generation if prior else 0,
        "expected_previous_sha256": stock_calendar_renew._previous_digest(prior),
        "review_kind": "unchanged_schedule" if prior else "updated_schedule",
        "official_checks": source_records,
        "admission": asdict(candidate),
    }
    _write_calendar_packet(packet_path, packet)
    return packet, (packet_path, nyse, nasdaq)


def _write_calendar_packet(path: Path, packet: dict) -> None:
    path.write_text(json.dumps(packet, default=datetime.isoformat), encoding="utf-8")
    path.chmod(0o600)


@pytest.fixture
def calendar_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOCK_DATA_ACCOUNT", "birja")
    monkeypatch.setenv("STOCK_DATA_SERVER", "birja")


def test_operator_calendar_requires_exact_private_official_records(tmp_path: Path) -> None:
    packet, paths = _calendar_files(tmp_path, NOW)
    first = stock_calendar_renew._read_review(*paths)
    assert first.digest == hashlib.sha256(paths[0].read_bytes()).hexdigest()
    paths[1].chmod(0o644)
    with pytest.raises(CatalogPublishError, match="mode-0600"):
        stock_calendar_renew._read_review(*paths)
    paths[1].chmod(0o600)
    packet["official_checks"][0]["url"] = "https://www.nyse.com/"
    _write_calendar_packet(paths[0], packet)
    with pytest.raises(CatalogPublishError, match="reviewed source evidence"):
        stock_calendar_renew._read_review(*paths)
    packet["official_checks"][0]["url"] = stock_calendar_renew._OFFICIAL_URLS["XNYS"]
    _write_calendar_packet(paths[0], packet)
    paths[1].write_bytes(paths[1].read_bytes() + b"\n")
    with pytest.raises(CatalogPublishError, match="reviewed source evidence"):
        stock_calendar_renew._read_review(*paths)


def test_operator_calendar_unchanged_schedule_still_requires_new_checks(
    tmp_path: Path, calendar_operator: None
) -> None:
    prior = evidence(NOW - timedelta(days=1))
    packet, paths = _calendar_files(tmp_path, NOW, prior)
    checked = stock_calendar_renew._read_review(*paths)
    candidate, account, server = stock_calendar_renew._prepare(checked, prior, NOW)

    assert (account, server) == ("birja", "birja")
    assert candidate.generation == prior.generation + 1
    assert candidate.calendar["operator_schedule_generation"] == prior.generation
    assert candidate.calendar["operator_packet_sha256"] == checked.digest
    assert candidate.calendar["official_checks"] == [
        check.model_dump(mode="json") for check in checked.packet.official_checks
    ]

    packet["official_checks"][0]["checked_at"] = prior.reviewed_at.isoformat()
    _write_calendar_packet(paths[0], packet)
    with pytest.raises(CatalogPublishError, match="fresh official checks"):
        stock_calendar_renew._prepare(stock_calendar_renew._read_review(*paths), prior, NOW)

    packet["official_checks"][0]["checked_at"] = (NOW - timedelta(hours=20)).isoformat()
    _write_calendar_packet(paths[0], packet)
    with pytest.raises(CatalogPublishError, match="fresh and match both"):
        stock_calendar_renew._prepare(stock_calendar_renew._read_review(*paths), prior, NOW)

    packet["official_checks"][0]["checked_at"] = (NOW - timedelta(minutes=1)).isoformat()
    packet["admission"]["calendar"]["version"] += "/changed"
    _write_calendar_packet(paths[0], packet)
    with pytest.raises(CatalogPublishError, match="updated-schedule review"):
        stock_calendar_renew._prepare(stock_calendar_renew._read_review(*paths), prior, NOW)


async def test_operator_calendar_commits_exact_authority_and_sessions_together(
    engine: AsyncEngine,
    clean_stock_discovery: None,
    tmp_path: Path,
    calendar_operator: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    _, paths = _calendar_files(tmp_path, now)
    reviewed = stock_calendar_renew._read_review(*paths)
    migrator = create_async_engine(migration_url(), hide_parameters=True)
    try:
        operator = async_sessionmaker(migrator)
        observed = async_sessionmaker(engine)
        async with operator.begin() as db:
            report = await stock_calendar_renew._renew(db, reviewed, now)
            assert report["disposition"] == "reviewed"
        async with observed() as db:
            assert await load_sessions(db, now) == []
            assert await db.scalar(select(StockDataAdmission.id)) is None
        async with operator.begin() as db:
            with pytest.raises(CatalogPublishError, match="exact reviewed calendar packet"):
                await stock_calendar_renew._renew(db, reviewed, now, expected_sha="incorrect")

        async def failed_persist(*args, **kwargs) -> int:
            return 0

        with (
            monkeypatch.context() as patch,
            pytest.raises(CatalogPublishError, match="could not be persisted"),
        ):
            patch.setattr(stock_calendar_renew, "persist_sessions", failed_persist)
            async with operator.begin() as db:
                await stock_calendar_renew._renew(db, reviewed, now, expected_sha=reviewed.digest)
        async with observed() as db:
            assert await db.scalar(select(StockDataAdmission.id)) is None
            assert await load_sessions(db, now) == []

        async with operator.begin() as db:
            applied = await stock_calendar_renew._renew(
                db, reviewed, now, expected_sha=reviewed.digest
            )
            assert applied["sessions"] == 272
            async with observed() as reader:
                assert await load_sessions(reader, now) == []
        async with observed() as db:
            _, authority = await stock_calendar_renew._load(db)
            assert authority is not None
            rows = await load_sessions(db, now)
            assert {row.calendar_admission_generation for row in rows} == {authority.generation}
            assert session_at("NASDAQ", now, rows, authority).state != "unknown"
        async with operator.begin() as db:
            with pytest.raises(CatalogPublishError, match="prior calendar authority changed"):
                await stock_calendar_renew._renew(db, reviewed, now, expected_sha=reviewed.digest)

        later = now + timedelta(minutes=2)
        _, renewal_paths = _calendar_files(tmp_path, later, authority)
        renewed = stock_calendar_renew._read_review(*renewal_paths)
        async with operator.begin() as db:
            applied = await stock_calendar_renew._renew(
                db, renewed, later, expected_sha=renewed.digest
            )
            assert applied["generation"] == authority.generation + 1
        async with observed() as db:
            _, refreshed = await stock_calendar_renew._load(db)
            assert refreshed is not None
            assert (
                refreshed.calendar["operator_schedule_generation"]
                == authority.calendar["operator_schedule_generation"]
            )
            assert session_at("NYSE", later, rows, refreshed).state == "unknown"
            current = await load_sessions(db, later)
            assert session_at("NYSE", later, current, refreshed).state != "unknown"
    finally:
        await migrator.dispose()
