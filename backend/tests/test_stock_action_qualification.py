"""Verify the exact action-only entry point with private synthetic inputs."""

import asyncio
import json
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.corporate_action import StockActionState
from app.models.stock import StockDataAdmission, StockInstrument
from app.models.stock_catalog import StockCatalogAdmission
from app.services.dividend_source_evidence import DIVIDEND_EVIDENCE_FIELDS
from app.tasks import stock_action_qualification as qualification
from app.tasks import stock_actions
from app.tasks.stock_actions import WINDOW_KEY
from tests.guard import dividend_replay_stack, ensure_test_stack
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_stock_action_monitoring import (
    catalog_monitor as catalog_monitor,
)
from tests.test_stock_action_monitoring import (
    dividend_wire_facts,
)
from tests.test_stock_action_monitoring import (
    finance_0025 as finance_0025,
)
from tests.test_stock_action_monitoring import (
    finance_0026 as finance_0026,
)
from tests.test_stock_admission import action_admitted, admitted

pytestmark = pytest.mark.usefixtures("clean_account_attempts")


async def test_both_cohorts_complete_qualification_within_campaign_caps(
    catalog_monitor, redis_client, tmp_path, engine, monkeypatch
):
    _, settings, origin, binding, admission_id = catalog_monitor
    # This command qualifies the retained Phase 26 source on schema 0028.
    await asyncio.to_thread(run_test_migration, "0028")
    await install_current_test_grants()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    owner_email = qualification.SYNTHETIC_OWNER
    allowed = tmp_path / "allowlist"
    allowed.write_text(owner_email + "\n")
    allowed.chmod(0o600)
    async with factory.begin() as db:
        rows = (await db.scalars(select(StockInstrument))).all()
        for stock in rows:
            if stock.coin_id != binding.coin_id:
                stock.provider_asset_id = f"synthetic-{stock.coin_id}"
                stock.provider_verified_at = origin
        featured = next(
            stock
            for stock in rows
            if stock.coin_id != binding.coin_id and stock.listing_exchange == "NASDAQ"
        )
        symbol = await db.scalar(
            text("SELECT symbol FROM coins WHERE id=:coin"), {"coin": featured.coin_id}
        )
        featured_wire, featured_terms = dividend_wire_facts(
            origin,
            now,
            symbol,
            featured.provider_asset_id,
            "NASDAQ",
        )
        catalog_wire, catalog_terms = dividend_wire_facts(
            origin,
            now,
            "FQA",
            binding.provider_asset_id,
            binding.listing_exchange,
            catalog=(binding.catalog_id, binding.listing_id),
        )
        catalog_grant = await db.get(StockCatalogAdmission, admission_id)
        catalog_grant.scope = {**catalog_grant.scope, "dividend_evidence": [catalog_terms]}
        action_grant = action_admitted()
        action_grant = replace(
            action_grant,
            scope={**action_grant.scope, "dividend_evidence": [featured_terms]},
            allowed_fields=sorted(set(action_grant.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS),
        )
        for grant in (action_grant, admitted("reference")):
            db.add(
                StockDataAdmission(
                    **asdict(
                        replace(
                            grant,
                            reviewed_at=origin,
                            valid_from=origin,
                            valid_until=now + timedelta(hours=1),
                            quota={**grant.quota, "requests_per_minute": 200},
                        )
                    )
                )
            )
        owner_id = await db.scalar(
            text("INSERT INTO users(email) VALUES (:email) RETURNING id"),
            {"email": owner_email},
        )
        await db.execute(text("SELECT initialize_portfolio(:owner)"), {"owner": owner_id})
        system_id = await db.scalar(text("SELECT system_identifier::text FROM pg_control_system()"))
    settings = settings.model_copy(
        update={
            "auth_allowed_emails_file": str(allowed),
            "stock_data_owner_email": owner_email,
            "stock_data_owner_id": owner_id,
            "stock_actions_segment_days": 31,
            "stock_account_requests_per_minute": 200,
        }
    )
    if dividend_replay_stack() is not None:
        # run_command validates its fixed CLI profile even when the caller
        # supplies the database and cache. The injected clients stay on the
        # verified owned pair, and the CLI's actual target guard still runs.
        ensure_test_stack(
            engine.url.render_as_string(hide_password=False),
            os.environ["TEST_REDIS_URL"],
        )
        default_redis = "redis://:test@127.0.0.1:56379/0"
        settings = settings.model_copy(
            update={
                "database_url": "postgresql+asyncpg://birja_test:test@127.0.0.1:55432/birja_test",
                "redis_url": default_redis,
                "catalog_quote_redis_url": default_redis,
            }
        )
    source_digest = await qualification.source_digest(
        factory,
        settings,
        binding.catalog_id,
        binding.listing_id,
    )
    manifest = tmp_path / "manifest.json"
    campaign = {
        "mode": "fixture",
        "campaign_id": str(uuid4()),
        "started_at": now.isoformat(),
        "deadline": (now + timedelta(minutes=14)).isoformat(),
        "postgres_identity": str(system_id),
        "redis_identity": (await redis_client.info("server"))["run_id"],
        "account": settings.stock_data_account,
        "server": settings.stock_data_server,
        "private_destination": "disposable-fixture",
        "source_digest": source_digest,
        "available_requests_per_minute": 200,
        "max_attempts": 24,
        "max_replay_attempts": 4,
        "pagination_retry_reserve": 2,
        "replay": True,
        "featured": {"symbol": symbol, "event_id": featured_wire["id"]},
        "catalog": {
            "symbol": "FQA",
            "event_id": catalog_wire["id"],
            "catalog_id": binding.catalog_id,
            "listing_id": binding.listing_id,
        },
        "probe_start": now.date().isoformat(),
        "probe_end": now.date().isoformat(),
    }

    def write_manifest():
        manifest.write_text(json.dumps(campaign))
        manifest.chmod(0o600)

    calls = []
    seen_collector_pages = set()
    token_refused = False

    def respond(request):
        nonlocal token_refused
        params = dict(request.url.params)
        calls.append((request.url.host, params))
        if request.url.host == "stream.data.alpaca.markets":
            return httpx.Response(200, content=b"", headers={"Content-Type": "text/event-stream"})
        if "ids" in params:
            events = [row for row in (featured_wire, catalog_wire) if row["id"] in params["ids"]]
            cursor = None
        else:
            symbols = params["symbols"].split(",")
            if params.get("page_token") and not token_refused:
                token_refused = True
                return httpx.Response(400, json={"message": "Expired page token"})
            events = [
                row
                for row in (featured_wire, catalog_wire)
                if row["symbol"] in symbols
                and params["start"] <= row["process_date"] <= params["end"]
            ]
            key = (params["symbols"], params["start"], params["end"])
            cursor = None
            if len(symbols) == 20 and key not in seen_collector_pages:
                seen_collector_pages.add(key)
                cursor = "accepted-page"
            elif params.get("page_token"):
                events = []
        return httpx.Response(
            200,
            json={"corporate_actions": {"cash_dividends": events}, "next_page_token": cursor},
        )

    async def advance_cycle(_seconds):
        await redis_client.delete(WINDOW_KEY)

    class InterruptedCampaign(Exception):
        pass

    async def interrupted(_seconds):
        raise InterruptedCampaign

    async def financial_effect(*_args, **_kwargs):
        pytest.fail("qualification reached a financial effect")

    monkeypatch.setattr(stock_actions, "apply_due_actions", financial_effect)
    monkeypatch.setattr(stock_actions, "_monitor_dividend_entitlements", financial_effect)

    write_manifest()
    options = dict(
        settings=settings,
        sessionmaker=factory,
        redis=redis_client,
        upstream=httpx.MockTransport(respond),
        sleep=advance_cycle,
    )
    check = await qualification.run_command(
        ["--manifest", str(manifest), "--check-only"], **options
    )
    assert check["status"] == "ready" and not calls, check
    assert check["minimum_attempts"] == 14
    assert check["rest_segments"] == {"featured": 3, "catalog": 3}

    reviewed = qualification.Manifest.model_validate_json(json.dumps(campaign))
    authority, _ = await qualification._inspection(factory, redis_client, settings, reviewed)
    policy_key = stock_actions._featured_proof_key(
        authority.grants,
        list(authority.featured),
        {"account": settings.stock_data_account, "server": settings.stock_data_server},
        origin,
        settings.stock_actions_segment_days,
    )
    target = authority.clock
    coins = [mapping.coin_id for mapping in authority.featured]
    split_window = {
        "policy_key": policy_key,
        "state_epoch": 1,
        "target_until": target.isoformat(),
        "next_date": origin.date().isoformat(),
        "replay_frontier": origin.isoformat(),
        "replay_end": (origin + (target - origin) * 0.6).isoformat(),
    }
    split_states = {
        coin: StockActionState(
            coin_id=coin,
            admission_generation=authority.grants["actions"].generation,
            epoch=1,
            staged_continuation=split_window,
        )
        for coin in coins
    }
    async with factory() as db:
        estimate = await qualification._resume_estimate(
            db,
            split_states,
            coins,
            "featured",
            action_grant.generation,
            policy_key,
            origin,
            authority,
            settings,
        )
    assert estimate is not None and estimate.replay_attempts == 2

    async with factory.begin() as db:
        isolated = StockActionState(
            coin_id=featured.coin_id,
            admission_generation=authority.grants["actions"].generation,
            epoch=1,
            journal_start_at=origin,
            complete_from=origin,
            staged_continuation={
                "policy_key": policy_key,
                "state_epoch": 1,
                "target_until": target.isoformat(),
                "next_date": (target.date() + timedelta(days=91)).isoformat(),
                "replay_frontier": target.isoformat(),
                "replay_end": target.isoformat(),
                "replay_terminal": {
                    "start": origin.isoformat(),
                    "terminal_start": origin.isoformat(),
                    "end": target.isoformat(),
                    "target": target.isoformat(),
                    "reason": "historical_until_close",
                },
            },
        )
        db.add(isolated)
    campaign["max_attempts"] = 12
    write_manifest()
    interrupted_progress = await qualification.run_command(
        ["--manifest", str(manifest), "--run"], **options
    )
    assert interrupted_progress["status"] == "pending"
    assert interrupted_progress["reason"] == "attempt_headroom" and not calls

    async with factory.begin() as db:
        staged = (await db.get_one(StockActionState, featured.coin_id)).staged_continuation
        db.add_all(
            StockActionState(
                coin_id=coin,
                admission_generation=authority.grants["actions"].generation,
                epoch=1,
                journal_start_at=origin,
                complete_from=origin,
                staged_continuation=staged,
            )
            for coin in coins
            if coin != featured.coin_id
        )
    initial_manifest = campaign | {"max_attempts": 24}
    campaign.update(campaign_id=str(uuid4()), started_at=datetime.now(UTC).isoformat())
    write_manifest()
    replacement = await qualification.run_command(["--manifest", str(manifest), "--run"], **options)
    assert replacement["status"] == "pending"
    assert replacement["reason"] == "attempt_headroom" and not calls
    campaign["max_attempts"] = initial_manifest["max_attempts"]
    write_manifest()
    replacement_check = await qualification.run_command(
        ["--manifest", str(manifest), "--check-only"], **options
    )
    assert replacement_check["status"] == "ready" and not calls, replacement_check
    assert replacement_check["known_chunks"]["featured"] == 2
    assert replacement_check["estimated_cycles"] >= 2

    # Each older target needs one replay. Each qualifying target needs one
    # replay and four known-ID chunks, so catalog's four-attempt share needs
    # a third cycle even though all twelve attempts fit the campaign.
    older_target = target.replace(microsecond=0)
    qualifying_at = older_target + timedelta(microseconds=1)
    estimated_authority = replace(authority, clock=qualifying_at)
    older = qualification._ResumeEstimate(
        older_target, older_target.date() + timedelta(days=91), 0, 1
    )
    ready_probe_receipt = {
        "probes": {
            f"{cohort}_{kind}": "verified"
            for cohort in ("featured", "catalog")
            for kind in ("discovery", "known")
        },
        "attempts": [],
    }
    cadence = timedelta(seconds=settings.stock_actions_poll_interval_seconds)
    short_window = reviewed.model_copy(
        update={"started_at": qualifying_at, "deadline": qualifying_at + 1.5 * cadence}
    )
    estimates = (
        estimated_authority,
        ready_probe_receipt,
        {},
        {"featured": older, "catalog": older},
        {"featured": 128, "catalog": 128},
    )
    with pytest.raises(qualification.ActionError, match="time_headroom"):
        qualification._feasibility(settings, short_window, *estimates)
    long_window = short_window.model_copy(update={"deadline": qualifying_at + 3 * cadence})
    paired = qualification._feasibility(settings, long_window, *estimates)
    assert paired["estimated_cycles"] == 3 and paired["minimum_attempts"] == 12

    # Four campaign attempts remain. Catalog needs two exact-ID requests and
    # replay, but its first-cycle share is two. A second poll must fit.
    completed_rest = qualifying_at.date() + timedelta(days=91)
    remaining = {
        "featured": qualification._ResumeEstimate(qualifying_at, completed_rest, 0, 1),
        "catalog": qualification._ResumeEstimate(qualifying_at, completed_rest, 64, 1),
    }
    limited = short_window.model_copy(
        update={
            "deadline": qualifying_at + cadence,
            "max_attempts": 4,
            "pagination_retry_reserve": 0,
        }
    )
    with pytest.raises(qualification.ActionError, match="time_headroom"):
        qualification._feasibility(
            settings, limited, estimated_authority, ready_probe_receipt, {}, remaining, {}
        )

    # Five requests per qualifying target take two paired cycles. Both fixed
    # targets expire before the next cycle at this valid 30-second health age.
    fresh_targets = {
        cohort: qualification._ResumeEstimate(qualifying_at, qualifying_at.date(), 1, 1)
        for cohort in ("featured", "catalog")
    }
    short_health = settings.model_copy(update={"stock_actions_health_max_age_seconds": 30})
    exact_budget = long_window.model_copy(
        update={"max_attempts": 10, "pagination_retry_reserve": 0}
    )
    with pytest.raises(qualification.ActionError, match="coverage_time_headroom"):
        qualification._feasibility(
            short_health,
            exact_budget,
            estimated_authority,
            ready_probe_receipt,
            {},
            fresh_targets,
            {},
        )
    assert (
        qualification._feasibility(
            settings,
            exact_budget,
            estimated_authority,
            ready_probe_receipt,
            {},
            fresh_targets,
            {},
        )["estimated_cycles"]
        == 2
    )
    # A cached proof must stay usable until the remaining cohort finishes.
    with pytest.raises(qualification.ActionError, match="coverage_time_headroom"):
        qualification._feasibility(
            settings,
            exact_budget,
            estimated_authority,
            ready_probe_receipt,
            {"featured": qualifying_at + timedelta(seconds=30)},
            {"catalog": replace(fresh_targets["catalog"], remaining_ids=160)},
            {},
        )

    async with factory.begin() as db:
        await db.execute(delete(StockActionState).where(StockActionState.coin_id.in_(coins)))
    campaign.update(initial_manifest)
    write_manifest()

    with pytest.raises(InterruptedCampaign):
        await qualification.run_command(
            ["--manifest", str(manifest), "--run"], **(options | {"sleep": interrupted})
        )
    assert token_refused
    run = await qualification.run_command(["--manifest", str(manifest), "--run"], **options)
    assert run["status"] == "complete" and run["financial_noop"], run
    assert run["attempts"] == len(calls) <= 24
    assert run["replay_attempts"] == 2
    assert run["max_cycle_attempts"] <= 8 and run["cycles"] > 1
    assert len(run["probes"]) == 4
    assert all(run["attempts_by_stage"][stage] == 1 for stage in run["probes"])
    resumed = await qualification.run_command(["--manifest", str(manifest), "--run"], **options)
    assert resumed == run and resumed["attempts"] == len(calls)

    async with factory.begin() as db:
        state = await db.get(StockActionState, featured.coin_id)
        assert state is not None
        completed_stage = state.staged_continuation
        assert completed_stage is not None
        marker = completed_stage["last_completed"]
        replay = marker["replay"] | {"terminal_start": (origin - timedelta(days=1)).isoformat()}
        state.staged_continuation = completed_stage | {
            "last_completed": marker | {"replay": replay}
        }

    stale = await qualification.run_command(["--manifest", str(manifest), "--run"], **options)
    assert stale["status"] == "pending" and stale["reason"] == "coverage_pending"
    assert stale["cohorts"] == ["catalog"]
    assert stale["attempts"] == len(calls) == run["attempts"]

    async with factory.begin() as db:
        state = await db.get(StockActionState, featured.coin_id)
        assert state is not None
        state.staged_continuation = completed_stage
        reference = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "reference")
        )
        assert reference is not None
        reference.generation += 1

    new_digest = await qualification.source_digest(
        factory, settings, binding.catalog_id, binding.listing_id
    )
    reviewed = qualification.Manifest.model_validate_json(
        json.dumps(campaign | {"source_digest": new_digest})
    )
    current, _ = await qualification._inspection(factory, redis_client, settings, reviewed)
    assert current.grants["actions"].generation == action_grant.generation
    renewed, _, _ = await qualification._progress(factory, current, reviewed, settings)
    assert "featured" not in renewed and len(calls) == run["attempts"]

    async with factory.begin() as db:
        reference = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "reference")
        )
        assert reference is not None
        reference.generation -= 1

    campaign["max_attempts"] = 2
    campaign["campaign_id"] = str(uuid4())
    write_manifest()
    refused = await qualification.run_command(
        ["--manifest", str(manifest), "--check-only"], **options
    )
    assert refused["status"] == "pending" and refused["reason"] == "attempt_headroom"
    assert len(calls) == run["attempts"]

    campaign["max_attempts"] = 8
    campaign["replay"] = False
    write_manifest()
    rest_only = await qualification.run_command(["--manifest", str(manifest), "--run"], **options)
    assert rest_only["status"] == "pending" and rest_only["reason"] == "replay_not_requested"
    assert rest_only["attempts"] == 4 and rest_only["replay_attempts"] == 0

    campaign["postgres_identity"] = "0"
    campaign["campaign_id"] = str(uuid4())
    write_manifest()
    before_refusal = len(calls)
    mismatch = await qualification.run_command(
        ["--manifest", str(manifest), "--check-only"], **options
    )
    assert mismatch["reason"] == "fixture_identity" and len(calls) == before_refusal

    class DelayedBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.sleep(8)
            yield b"{}"

    async def assert_deadline(delay_at):
        attempts_before_deadline = []

        async def delayed(request):
            attempts_before_deadline.append(request.url.host)
            if delay_at == "headers":
                await asyncio.sleep(8)
            return httpx.Response(200, stream=DelayedBody())

        campaign.update(
            campaign_id=str(uuid4()),
            postgres_identity=str(system_id),
            deadline=(datetime.now(UTC) + timedelta(seconds=3)).isoformat(),
        )
        write_manifest()
        deadline = await qualification.run_command(
            ["--manifest", str(manifest), "--run"],
            **(options | {"upstream": httpx.MockTransport(delayed)}),
        )
        assert deadline["status"] == "pending" and deadline["reason"] == "campaign_deadline"
        assert deadline["attempts"] == len(attempts_before_deadline) == 1
        receipt = manifest.with_name(f".stock-actions-{campaign['campaign_id']}.json")
        persisted = json.loads(receipt.read_text())
        assert len(persisted["attempts"]) == 1 and "result" not in persisted

    await assert_deadline("headers")
    await assert_deadline("body")

    guarded_manifest = qualification.Manifest.model_validate_json(json.dumps(initial_manifest))
    current, _ = await qualification._inspection(factory, redis_client, settings, guarded_manifest)
    delayed_intervals = []
    upstream_destinations = []
    admitted_request = qualification._admitted_request
    make_budget = stock_actions._cycle_budget

    async def latest_authority():
        return current

    async def slow_admission(campaign, latest, params, *, replay):
        if replay:
            delayed_intervals.append((params["since"], params["until"]))
            await asyncio.sleep(8)
        await admitted_request(campaign, latest, params, replay=replay)

    def upstream(request):
        upstream_destinations.append(str(request.url.copy_with(query=None)))
        return respond(request)

    def test_budget(config):
        return replace(make_budget(config), attempt_seconds=0.75)

    guarded_campaign = qualification._Campaign(
        guarded_manifest,
        current,
        tmp_path / "guarded-replay.json",
        {"attempts": []},
        latest_authority,
        factory,
        settings,
    )
    await redis_client.delete(WINDOW_KEY)
    with monkeypatch.context() as local:
        local.setattr(qualification, "_admitted_request", slow_admission)
        local.setattr(stock_actions, "_cycle_budget", test_budget)
        async with httpx.AsyncClient(
            trust_env=False,
            transport=qualification._QualifiedTransport(
                guarded_campaign, httpx.MockTransport(upstream)
            ),
        ) as http:
            result = await stock_actions.run_stock_action_cycle(
                sessionmaker=factory,
                redis=redis_client,
                http=http,
                settings=settings,
                source_only=True,
                qualification_cohorts=frozenset({"featured"}),
            )
    assert result.status == "source_error" and len(delayed_intervals) == 1
    assert qualification.REPLAY_URL not in upstream_destinations
    assert all(row["kind"] == "rest" for row in guarded_campaign.owner["attempts"])
    async with factory() as db:
        state = await db.get_one(StockActionState, featured.coin_id)
        retained = state.staged_continuation
        assert retained is not None
        assert (retained["replay_frontier"], retained["replay_end"]) == delayed_intervals[0]
