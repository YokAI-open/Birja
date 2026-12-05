"""Rehearse approved source replacement and exact re-observation in one test store."""

import asyncio
import hashlib
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import SchedulerSettings
from app.models.corporate_action import (
    StockActionEvent,
    StockActionObservation,
    StockActionResolution,
    StockActionRevision,
    StockActionState,
    StockDividendEntitlement,
)
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog import StockCatalogAdmission
from app.services.corporate_actions import derive_dividend_entitlements
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.services.dividends import DividendRefused, process_dividend
from app.services.stock_catalog_actions import load_catalog_action_authority
from app.services.stock_catalog_promotion import CATALOG_ACTION_FIELDS
from app.services.stock_catalog_publish import CatalogPublishError
from app.services.stock_sessions import build_sessions, load_sessions
from app.tasks import stock_actions, stock_calendar_renew, stock_catalog_import
from tests.portfolio_fixtures import economic_snapshot, seed_portfolio_world
from tests.stock_action_fixtures import synthetic_opening
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_stock_action_monitoring import clean_account_attempts as clean_account_attempts
from tests.test_stock_action_monitoring import dividend_wire_facts
from tests.test_stock_admission import action_admitted, admitted
from tests.test_stock_catalog_finance_migration import finance_0025 as finance_0025
from tests.test_stock_catalog_promotion import (
    ACCOUNT,
    FIRST_ASSET,
    SERVER,
    _listing,
    _promote,
    _reviewed_grant,
)
from tests.test_stock_catalog_promotion import finance_0026 as finance_0026
from tests.test_stock_catalog_publish import _manifest, _publish, _rights
from tests.test_stock_sessions import _calendar_files, evidence
from tests.test_stock_sessions import calendar_operator as calendar_operator


def _past_dividend(origin, now, symbol, asset, venue, day, *, catalog=None):
    wire, review = dividend_wire_facts(origin, now, symbol, asset, venue, catalog=catalog)
    dates = {"ex_date": day, "record_date": day, "payable_date": day, "process_date": day}
    return wire | dates, review | dates


def _action_packet(binding, reviewed, reviewed_at, origin, until):
    return {
        "artifact": "catalog_actions",
        "reference": "Synthetic exact replacement review",
        "reviewed_at": reviewed_at.isoformat(),
        "valid_until": until.isoformat(),
        "fields": CATALOG_ACTION_FIELDS,
        "scope": {
            "account": ACCOUNT,
            "server": SERVER,
            "feed": "alpaca-corporate-actions",
            "catalog_id": str(binding.catalog_id),
            "listing_id": str(binding.listing_id),
            "provider_asset_id": binding.provider_asset_id,
            "all_us_replay_ingress": True,
            "known_id_recheck": True,
            "replay_region": "us",
            "rest_symbols": [binding.provider_symbol],
            "history_start": origin.date().isoformat(),
            "future_through": (until.date() + timedelta(days=90)).isoformat(),
            "mutation_start": origin.isoformat(),
            "requests_per_minute": 200,
            "symbols_per_request": 1,
            "max_response_bytes": 262144,
            "dividend_evidence": [reviewed],
        },
    }


def _write_packet(path, admission, **options):
    raw = json.dumps({"version": 1, "admissions": [admission], **options}).encode()
    path.write_bytes(raw)
    path.chmod(0o600)
    return hashlib.sha256(raw).hexdigest()


async def _admission_snapshot(reader, catalog_id):
    async with reader() as db:
        catalog = (
            await db.execute(
                select(
                    StockCatalogAdmission.id,
                    StockCatalogAdmission.valid_until,
                    StockCatalogAdmission.revoked_at,
                    StockCatalogAdmission.scope,
                )
                .where(StockCatalogAdmission.scope["catalog_id"].astext == str(catalog_id))
                .order_by(StockCatalogAdmission.id)
            )
        ).all()
        _, calendar = await stock_calendar_renew._load(db)
        return catalog, calendar, await load_sessions(db, datetime.now(UTC))


async def _history(reader):
    async with reader() as db:
        revisions = (
            await db.execute(
                select(
                    StockActionEvent.id,
                    StockActionEvent.current_revision_id,
                    StockActionRevision.fingerprint,
                    StockActionRevision.verified_cutoff,
                )
                .join(
                    StockActionRevision,
                    StockActionEvent.current_revision_id == StockActionRevision.id,
                )
                .order_by(StockActionEvent.id)
            )
        ).all()
        resolutions = (
            await db.scalars(select(StockActionResolution.id).order_by(StockActionResolution.id))
        ).all()
        return await economic_snapshot(await db.connection()), revisions, resolutions


async def test_reviewed_replacement_restores_current_dividend_proofs_in_same_store(
    engine, finance_0026, redis_client, tmp_path, calendar_operator
):
    await asyncio.to_thread(run_test_migration, "head")
    await install_current_test_grants()
    async with engine.begin() as admin:
        assert await admin.scalar(text("SELECT current_database()")) == "birja_test"
        await admin.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await admin.execute(text("ALTER ROLE birja_scheduler PASSWORD 'test-only-action-renewal'"))
    operator_engine = finance_0026.kw["bind"]
    reader = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    prior_clock = now - timedelta(minutes=10)
    cutoff = max(
        session.opens_at
        for session in build_sessions(prior_clock, evidence(prior_clock))
        if session.exchange == "NASDAQ" and session.opens_at and session.opens_at < prior_clock
    )
    origin = cutoff - timedelta(minutes=20)
    until = now + timedelta(hours=2)
    rights = tuple(
        right.model_copy(update={"reviewed_at": origin, "valid_until": until})
        for right in _rights()
    )
    async with finance_0026.begin() as db:
        for right in rights:
            db.add(StockCatalogAdmission(**right.model_dump(), scope={}))
    generation = await _publish(finance_0026, _manifest(origin, rights=rights), None, now=origin)
    listing = await _listing(finance_0026, generation.generation_id, "FQA")
    execution = await _reviewed_grant(
        finance_0026, listing, FIRST_ASSET, origin, asset_valid_until=until
    )
    async with finance_0026.begin() as db:
        execution_scope = await db.get(StockCatalogAdmission, execution)
        assert execution_scope is not None
        execution_scope.is_fixture = False
        execution_scope.valid_until = until
    binding = await _promote(finance_0026, listing, execution, origin, allow_fixture=False)
    day = cutoff.date().isoformat()
    catalog_wire, catalog_review = _past_dividend(
        origin,
        now,
        binding.provider_symbol,
        binding.provider_asset_id,
        binding.listing_exchange,
        day,
        catalog=(binding.catalog_id, binding.listing_id),
    )
    prior_path = tmp_path / "catalog.json"
    command = ["admit", str(prior_path), "--expect-generation", str(generation.generation_id)]
    old = _action_packet(binding, catalog_review, prior_clock, origin, until)
    digest = _write_packet(prior_path, old)
    prior = await stock_catalog_import._admit(
        operator_engine,
        stock_catalog_import._args([*command, "--apply", "--expected-packet-sha", digest]),
    )
    prior_id = int(prior["admission_ids"][0])

    _, files = _calendar_files(tmp_path, prior_clock)
    initial = stock_calendar_renew._read_review(*files)
    async with finance_0026.begin() as db:
        await stock_calendar_renew._renew(db, initial, prior_clock, expected_sha=initial.digest)
        world = await seed_portfolio_world(await db.connection())

    async with reader.begin() as db:
        mappings = await stock_actions.load_stock_catalog(db)
        featured = next(mapping for mapping in mappings if mapping.symbol == "AAPL")
        for mapping in mappings:
            instrument = await db.get(StockInstrument, mapping.coin_id)
            assert instrument is not None
            instrument.provider_asset_id = f"synthetic-{mapping.coin_id}"
            instrument.provider_verified_at = origin
        featured_wire, featured_review = _past_dividend(
            origin, now, "AAPL", f"synthetic-{featured.coin_id}", featured.listing_exchange, day
        )
        action = action_admitted()
        for grant in (
            replace(
                action,
                scope={**action.scope, "dividend_evidence": [featured_review]},
                allowed_fields=sorted(set(action.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS),
            ),
            admitted("reference"),
        ):
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            grant,
                            reviewed_at=prior_clock,
                            valid_from=origin,
                            valid_until=until,
                            quota={**grant.quota, "requests_per_minute": 200},
                        )
                    )
                )
            )
        db.add(
            StockActionState(
                coin_id=featured.coin_id,
                admission_generation=action.generation,
                journal_start_at=origin,
                complete_from=origin,
            )
        )
        state = await db.get(StockActionState, binding.coin_id)
        assert state is not None
        state.journal_start_at = state.complete_from = origin
        for coin_id in (featured.coin_id, binding.coin_id):
            await synthetic_opening(
                db, coin_id, world.owner, origin + timedelta(minutes=1), portfolio_id=world.first
            )

    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "stream.data.alpaca.markets":
            return httpx.Response(200, content=b"", headers={"Content-Type": "text/event-stream"})
        assert (request.url.host, request.url.path) == (
            "data.alpaca.markets",
            "/v1/corporate-actions",
        )
        params = request.url.params
        if "ids" in params:
            events = [row for row in (featured_wire, catalog_wire) if row["id"] in params["ids"]]
        else:
            symbols = params["symbols"].split(",")
            events = [
                row
                for row in (featured_wire, catalog_wire)
                if row["symbol"] in symbols and params["start"] <= day <= params["end"]
            ]
        return httpx.Response(
            200, json={"corporate_actions": {"cash_dividends": events}, "next_page_token": None}
        )

    scheduler_engine = create_async_engine(
        engine.url.set(username="birja_scheduler", password="test-only-action-renewal"),
        hide_parameters=True,
    )
    scheduler = async_sessionmaker(scheduler_engine, expire_on_commit=False)
    settings = SchedulerSettings(
        env="test",
        database_url=str(engine.url),
        redis_url="redis://:test@127.0.0.1:56379/0",
        alpaca_api_key="synthetic",
        alpaca_secret_key="synthetic",
        stock_data_account=ACCOUNT,
        stock_data_server=SERVER,
        stock_actions_enabled=True,
        stock_actions_coverage_start=origin,
        stock_actions_segment_days=100,
        stock_account_requests_per_minute=200,
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond), trust_env=False
        ) as http:

            async def collect():
                await redis_client.delete(stock_actions.WINDOW_KEY)
                return await stock_actions.run_stock_action_cycle(
                    sessionmaker=scheduler, redis=redis_client, http=http, settings=settings
                )

            assert (await collect()).status == "ok"
            original = await _history(reader)
            assert len(original[1]) == 2
            async with reader() as db:
                snapshots = (
                    await db.scalars(
                        select(StockDividendEntitlement).order_by(StockDividendEntitlement.id)
                    )
                ).all()
                assert [row.eligible_quantity for row in snapshots] == [Decimal(2)] * 2

            at = datetime.now(UTC)
            # Set the isolated predecessor's expiry to represent a missed renewal.
            async with reader.begin() as db:
                expiry = at - timedelta(seconds=1)
                await db.execute(
                    update(StockDataAdmission)
                    .where(StockDataAdmission.product.in_(("actions", "calendar")))
                    .values(valid_until=expiry)
                )
                await db.execute(
                    update(StockCatalogAdmission)
                    .where(StockCatalogAdmission.id == prior_id)
                    .values(valid_until=expiry)
                )
            before = len(requests)
            assert (await collect()).status == "source_error"
            assert len(requests) == before
            expired = await _admission_snapshot(reader, binding.catalog_id)
            assert await _history(reader) == original

            renewed_catalog = catalog_review | {
                "reviewed_at": at.isoformat(),
                "evidence_digest": "b" * 64,
            }
            replacement = _action_packet(binding, renewed_catalog, at, origin, until)
            _write_packet(prior_path, replacement | {"valid_until": expiry.isoformat()})
            with pytest.raises(CatalogPublishError, match="UTC validity"):
                await stock_catalog_import._admit(
                    operator_engine, stock_catalog_import._args(command)
                )
            _write_packet(prior_path, replacement, revoke_ids=[prior_id])
            with pytest.raises(CatalogPublishError, match="current live admission"):
                await stock_catalog_import._admit(
                    operator_engine, stock_catalog_import._args(command)
                )
            digest = _write_packet(prior_path, replacement)
            with pytest.raises(CatalogPublishError, match="exact reviewed admission"):
                await stock_catalog_import._admit(
                    operator_engine,
                    stock_catalog_import._args(
                        [*command, "--apply", "--expected-packet-sha", "0" * 64]
                    ),
                )
            preview = await stock_catalog_import._admit(
                operator_engine, stock_catalog_import._args(command)
            )
            assert preview["disposition"] == "reviewed" and preview["packet_sha256"] == digest
            _, renewal_files = _calendar_files(tmp_path, at, expired[1])
            renewal = stock_calendar_renew._read_review(*renewal_files)
            async with finance_0026.begin() as db:
                with pytest.raises(CatalogPublishError, match="exact reviewed calendar packet"):
                    await stock_calendar_renew._renew(db, renewal, at, expected_sha="0" * 64)
                await stock_calendar_renew._renew(db, renewal, at)
            assert await _admission_snapshot(reader, binding.catalog_id) == expired

            applied = await stock_catalog_import._admit(
                operator_engine,
                stock_catalog_import._args([*command, "--apply", "--expected-packet-sha", digest]),
            )
            new_id = int(applied["admission_ids"][0])
            async with finance_0026.begin() as db:
                renewed_calendar = await stock_calendar_renew._renew(
                    db, renewal, at, expected_sha=renewal.digest
                )
                grant = await db.scalar(
                    select(StockDataAdmission)
                    .where(StockDataAdmission.product == "actions")
                    .with_for_update()
                )
                assert grant is not None
                grant.generation += 1
                featured_generation = grant.generation
                grant.reviewed_at = at
                grant.valid_until = until
                grant.scope = {
                    **grant.scope,
                    "dividend_evidence": [
                        featured_review
                        | {"reviewed_at": at.isoformat(), "evidence_digest": "b" * 64}
                    ],
                }
            current = await _admission_snapshot(reader, binding.catalog_id)
            assert current[1].generation == renewed_calendar["generation"]
            assert len(current[2]) == 272
            assert {session.calendar_admission_generation for session in current[2]} == {
                current[1].generation
            }
            assert next(row for row in current[0] if row.id == prior_id) == next(
                row for row in expired[0] if row.id == prior_id
            )
            assert current[0][-1].id == new_id
            assert current[0][-1].scope["dividend_evidence"] == [renewed_catalog]
            assert (await collect()).status == "ok"
            requested = [
                request.url.params["ids"]
                for request in requests[before:]
                if "ids" in request.url.params
            ]
            assert set(requested) == {featured_wire["id"], catalog_wire["id"]}

        assert await _history(reader) == original
        for snapshot in snapshots:
            async with scheduler() as db:
                assert (await db.execute(text("SELECT session_user, current_user"))).one() == (
                    "birja_scheduler",
                    "birja_scheduler",
                )
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege("
                        "current_user, 'stock_catalog_admissions', 'INSERT')"
                    )
                )
                event = await db.get(StockActionEvent, snapshot.event_id)
                assert event is not None
                is_catalog = event.coin_id == binding.coin_id
                catalog_authority = None
                if is_catalog:
                    catalog_authority = await load_catalog_action_authority(
                        db, binding.coin_id, datetime.now(UTC), account=ACCOUNT, server=SERVER
                    )
                    assert (
                        catalog_authority is not None and catalog_authority.admission_id == new_id
                    )
                state = await db.get(StockActionState, event.coin_id)
                assert state is not None and state.journal_start_at == origin
                progress = state.staged_continuation["last_completed"]
                revision = await db.get(StockActionRevision, event.current_revision_id)
                assert revision is not None
                grant_id = new_id if is_catalog else featured_generation
                observation = await db.scalar(
                    select(StockActionObservation).where(
                        StockActionObservation.revision_id == revision.id,
                        StockActionObservation.admission_generation == grant_id,
                        StockActionObservation.cycle_id == progress["known_sweep_key"],
                    )
                )
                assert observation is not None
                assert progress["calendar_generation"] == current[1].generation
                assert state.admission_generation == grant_id and state.health == "current"
                (eligible,) = await derive_dividend_entitlements(
                    db,
                    event.id,
                    catalog=catalog_authority,
                )
                assert (eligible.id, eligible.eligible_quantity, eligible.fingerprint) == (
                    snapshot.id,
                    Decimal(2),
                    snapshot.fingerprint,
                )
                with pytest.raises(DividendRefused), db.no_autoflush:
                    async with db.begin_nested():
                        await process_dividend(
                            db,
                            portfolio_id=eligible.portfolio_id,
                            event_id=event.id,
                            entitlement_id=eligible.id,
                            expected_revision_fingerprint=revision.fingerprint,
                            expected_entitlement_fingerprint=eligible.fingerprint,
                        )
        assert await _history(reader) == original
    finally:
        await redis_client.delete(stock_actions.WINDOW_KEY)
        await scheduler_engine.dispose()
