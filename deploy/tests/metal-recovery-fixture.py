"""Bounded host and runtime witnesses for real metals upgrade and recovery tests."""

import asyncio
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path("/run/birja-witness")
DATABASE = "birja"
CLONE = "birja_restore_test"
MARKER = "org.birja.fixture.id"
SYMBOLS = ("XAU", "XAG", "XPT")
INITIAL = datetime(2026, 12, 10, 0, 16, tzinfo=UTC)
LATER = INITIAL + timedelta(days=1)
CAPTURE = INITIAL.replace(hour=22, minute=30)
INHERITED = (
    "users", "accounts", "auth_sessions", "holdings", "trades", "stock_fill_facts", "stock_ownership_movements",
    "stock_action_events", "stock_action_sources", "stock_action_revisions", "stock_dividend_launch_policy",
    "stock_dividend_payments", "stock_dividend_entitlements", "stock_dividend_decisions",
    "bond_issues", "bond_contract_reviews", "bond_contract_heads", "bond_obligations",
    "bond_input_versions", "bond_fill_facts", "bond_payment_receipts", "portfolio_daily_values",
    "portfolio_creations", "portfolio_initializations", "portfolio_lifecycle_closures", "portfolio_closure_intents",
)
METALS = ("metal_source_reviews", "metal_observations", "metal_collection_slots", "metal_fill_facts")
ROLE_PROBE = """
SELECT (SELECT version_num FROM alembic_version),session_user, current_user,
       (SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()),
       NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit)
FROM pg_roles WHERE rolname=session_user
"""


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def campaign(ops, root, archive, archive_sha, *, target="0033"):
    """Reuse the owned provider-free TLS transport, snapshot and clone guards."""
    recovery = ops.r
    assert target in {"0033", "0034"}

    class MetalRecovery(ops.BondRecoveryCampaign):
        def __init__(self):
            super().__init__(root, archive, archive_sha, None, None)
            self.name = f"birja-metal-recovery-{self.fixture_id}"
            self.labels = {"org.birja.fixture": "metal-recovery", MARKER: self.fixture_id}
            self.target = target

        def stage(self, source, build_current):
            self.staged = recovery.bundle_stage(
                self.archive, self.archive_sha, str(self.host),
                required_profile="deploy-recovery-v13" if target == "0034" else "deploy-recovery-v12",
            )
            self.current, self.image = build_current(self, source)
            self.predecessors = {}
            for revision in (("0031", "0032", "0033") if target == "0034" else ("0031", "0032")):
                lane = f"portfolio{revision}"
                database_image = self.source.build_retained_image(
                    self.root / f"build-{revision}", archive=self.archive, archive_sha=self.archive_sha, lane=lane
                )
                # The build helper takes its immutable context from the archive.
                self.predecessors[revision] = (self.root / f"build-{revision}", database_image)
            self.command(
                "/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=birja-metal-recovery-fixture", "-addext", "subjectAltName=DNS:postgres",
                "-keyout", self.key, "-out", self.ca,
            )
            self.ca.chmod(0o444)
            self.key.chmod(0o600)
            os.chown(self.key, 70, 70)
            inputs = {
                "metal-recovery-fixture.py": Path(__file__),
                "bond_witness.py": ROOT / "deploy/tests/bond-release-fixture.py",
                "bond_payment_fixtures.py": ROOT / "backend/tests/bond_payment_fixtures.py",
                "inputs.json": ROOT / ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json",
            }
            self.witness_mounts = ["-v", f"{self.ca}:{RUNTIME / 'ca.crt'}:ro"]
            for name, path in inputs.items():
                staged = self.root / name
                shutil.copyfile(path, staged)
                staged.chmod(0o444)
                self.witness_mounts.extend(("-v", f"{staged}:{RUNTIME / name}:ro"))

        def runtime_args(self, role, network, *, database=DATABASE, production=True):
            flags = super().runtime_args(role, network, database=database, production=production)
            if not production:
                flags[flags.index("ENV=test")] = "ENV=dev"
            return flags + [
                "-e", f"BIRJA_METAL_RECOVERY_ID={self.fixture_id}", "-e", "PYTHONDONTWRITEBYTECODE=1",
            ]

        def sql(self, identity, query, database=DATABASE, *args):
            self.owned("container", identity)
            assert database in {DATABASE, CLONE, "postgres", "birja_test"}
            return self.docker(
                "exec", "-i", identity, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                "-U", "birja_test", "-d", database, *args, data=query.encode(),
            )

        def bootstrap(self, postgres, checkout):
            self.sql(postgres, (checkout / "deploy/db/bootstrap-roles.sql").read_text(), DATABASE,
                     "-v", "bootstrap=birja_test", "-v", f"db_name={DATABASE}", "-v", "apply=on",
                     "-v", "app_password=test-app", "-v", "scheduler_password=test-scheduler",
                     "-v", "migrator_password=fixture-migrator-only")

        def migrate(self, postgres, network, revision, previous):
            checkout, image = self.predecessors[revision] if revision != target else (self.staged, self.image)
            self.source.verify_image(image, json.loads(self.docker("image", "inspect", image["id"])))
            entered = time.monotonic()
            output = self.runtime(
                image["id"], "birja_migrator", "-m", "app.db.portfolio_migrate", database=DATABASE,
                production=previous is not None, network=network,
            )
            assert f"source_revision={previous} final={revision}".encode() in output, output
            self.bootstrap(postgres, checkout)
            assert self.sql(postgres, "SELECT version_num FROM alembic_version").strip().decode() == revision
            return {"input_revision": previous, "revision": revision, "runtime": image,
                    "elapsed_seconds": round(time.monotonic() - entered, 3)}

        def witness_run(self, network, revision, name, prior=None, *, database=DATABASE):
            image = self.predecessors[revision][1] if revision != target else self.image
            self.source.verify_image(image, json.loads(self.docker("image", "inspect", image["id"])))
            inspected = self.owned("network", network)
            assert inspected["Internal"] and len(inspected["Containers"]) == 2
            for container in inspected["Containers"]:
                settings = self.owned("container", container)
                assert settings["State"]["Running"] and not settings["HostConfig"]["PortBindings"]
            output = self.runtime(
                image["id"], "birja_migrator", RUNTIME / "metal-recovery-fixture.py", name, revision, database,
                data=json.dumps(prior).encode(), database=database, network=network, mounts=self.witness_mounts,
            )
            return json.loads(output.splitlines()[-1])

        def lane(self, origin):
            network, postgres = self.empty_database(origin)
            transitions = [self.migrate(postgres, network, origin, None)]
            inherited = self.witness_run(network, origin, "legacy")
            print(f"metal_recovery_origin={origin} populated=true", file=sys.stderr, flush=True)
            before = self.witness_run(network, origin, "inspect")
            if origin == "0031":
                transitions.append(self.migrate(postgres, network, "0032", "0031"))
                after = self.witness_run(network, "0032", "inspect")
                compare_inherited(before, after)
            seeded = self.witness_run(network, "0032", "metals", inherited)
            before = self.witness_run(network, "0032", "inspect")
            transitions.append(self.migrate(postgres, network, "0033", "0032"))
            after = self.witness_run(network, "0033", "inspect")
            compare_inherited(before, after)
            proof = self.witness_run(network, "0033", "capture", seeded)
            assert proof["check"]["new_metal_daily_rows"] >= 3
            if target == "0034":
                before_upgrade = self.witness_run(network, "0033", "inspect")
                transitions.append(self.migrate(postgres, network, target, "0033"))
                compare_inherited(before_upgrade, self.witness_run(network, target, "inspect"))
                assert self.witness_run(network, target, "replay", proof)["additional_ledger_effects"] == 0
            print(f"metal_recovery_origin={origin} upgraded_to={target}", file=sys.stderr, flush=True)
            authority = self.canonical(postgres, self.staged, DATABASE)["closure_contract"]
            result = {"origin": origin, "transitions": transitions, "inherited": before,
                      "capture": proof["check"], "authority": authority}
            return network, postgres, proof, result

        def empty_database(self, lane):
            network = self.network("upgrade-" + lane)
            postgres = self.postgres(network, self.volume("pg-" + lane))
            self.redis(network, self.volume("redis-" + lane))
            self.sql(postgres, f"CREATE DATABASE {DATABASE}", "postgres")
            # Create cluster roles and grant on the exact application database.
            self.roles(postgres)
            self.sql(postgres, "GRANT USAGE,CREATE ON SCHEMA public TO birja_migrator;"
                     "REVOKE CREATE ON SCHEMA public FROM PUBLIC,birja_app,birja_scheduler;"
                     "GRANT USAGE ON SCHEMA public TO birja_app,birja_scheduler;")
            return network, postgres

        def fresh_authority(self):
            network, postgres = self.empty_database("fresh-" + target)
            self.migrate(postgres, network, target, None)
            self.witness_run(network, target, "inspect")
            return self.canonical(postgres, self.staged, DATABASE)["closure_contract"]

        def restore_metals(self, postgres, expected_snapshot):
            from types import SimpleNamespace

            self.assert_lock()
            self.owned("container", postgres)
            producer = self.contracts.load("backup-snapshot", self.staged)
            consumer = self.contracts.load("verify-restore", self.staged)
            restic = self.staged / "tools/restic"
            assert recovery.digest(restic) == recovery.RESTIC_SHA
            repo = self.root / "restic"
            stage = self.root / ("snapshot-" + target)
            stage.mkdir(mode=0o700)
            job = producer.Job({
                "_synthetic": True, "state_dir": str(self.root), "password_file": str(self.password),
                "repository": str(repo), "source_project": "birja-ops-test", "docker_binary": "/usr/bin/docker",
                "restic_binary": str(restic), "db_user": "birja_test", "db_name": DATABASE,
                "release": self.image["source_commit"], "timeout_seconds": 120,
                "max_stage_bytes": 64 * 1024 * 1024,
            })
            job.dc = ["/usr/bin/docker", "exec", "-i", postgres]
            job.bundle, job.start_utc, job.data_epoch = stage, producer.utc(), int(time.time())
            job.snapshot()
            expected = json.loads((stage / "manifest.json").read_text())
            assert expected["revision"] == target
            shutil.copyfile(self.archive, stage / "recovery.tar.gz")
            files = ("database.dump", "manifest.json", "recovery.tar.gz")
            flags = [restic, "--repo", repo, "--password-file", self.password, "--no-cache"]
            self.command(*flags, "init")
            output = subprocess.run(
                list(map(str, flags)) + ["backup", "--json", *files], cwd=stage, env=recovery.ENV,
                check=True, capture_output=True, timeout=180,
            ).stdout
            snapshot, = [line["snapshot_id"] for line in map(json.loads, output.splitlines())
                         if line.get("message_type") == "summary"]
            require_snapshot(snapshot, expected_snapshot)
            try:
                require_snapshot(snapshot, "0" * 64)
            except ValueError:
                pass
            else:
                raise AssertionError("different encrypted snapshot accepted")
            restored = self.root / ("restored-" + target)
            self.command(*flags, "restore", "--verify", snapshot, "--target", restored, timeout=180)
            self.command(*flags, "check", "--read-data", timeout=180)
            for name in files:
                assert recovery.digest(restored / name) == recovery.digest(stage / name), name
            assert recovery.digest(restored / "recovery.tar.gz") == self.archive_sha
            network = self.network("restore-" + target)
            clone = self.postgres(network, self.volume("restore-pg"))
            redis = self.redis(network, self.volume("restore-redis"))
            assert self.redis_cmd(redis, "DBSIZE") == b"0"
            self.docker("exec", clone, "createdb", "-U", "birja_test", DATABASE)
            self.roles(clone)
            self.docker("exec", clone, "createdb", "-U", "birja_test", CLONE)
            self.sql(clone, f"REVOKE CONNECT ON DATABASE {CLONE} FROM PUBLIC,birja_app,birja_scheduler;"
                     "REVOKE CREATE ON SCHEMA public FROM PUBLIC;"
                     "GRANT USAGE,CREATE ON SCHEMA public TO birja_migrator;", CLONE)
            self.docker(
                "exec", "-i", clone, "pg_restore", "-U", "birja_test", "-d", CLONE,
                "--role=birja_migrator", "--no-acl", "--no-owner", "--exit-on-error", "--single-transaction",
                data=(restored / "database.dump").read_bytes(),
            )
            with patch.object(consumer, "sql", lambda _, query, db=CLONE: self.sql(clone, query, db)):
                consumer.restore_closure_authority([], expected)
                consumer.verify([], expected, quarantined=False)
            # Only the quarantined and independently authenticated fixture can
            # now serve the restricted private API. The source remains untouched.
            self.sql(clone, f"GRANT CONNECT ON DATABASE {CLONE} TO birja_app,birja_scheduler;", CLONE)
            canonical = self.canonical(clone, self.staged, CLONE)
            consumer.closure_evidence_matches(canonical, expected)
            assert canonical["closure_contract"] == expected["closure_contract"]
            self.assert_lock()
            print("metal_recovery_isolated_clone=regranted", file=sys.stderr, flush=True)
            return SimpleNamespace(postgres=clone, network=network, canonical=canonical, proof={
                "snapshot_id": snapshot, "archive_sha256": self.archive_sha,
                "manifest_sha256": recovery.digest(restored / "manifest.json"),
                "dump_sha256": recovery.digest(restored / "database.dump"),
                "canonical_sha256": fingerprint(canonical), "authority": canonical["closure_contract"],
                "identity_sequences": len(canonical["identity_state"]),
                "database_tables": len(canonical["tables"]), "quarantine_regranted": True,
            })

        def cold_and_replay(self, direct, expected_snapshot=None):
            _, postgres, source, _ = direct
            with self.producer.acquire_operation_lock(self.root / "operation.lock") as lock:
                self.descriptor = lock.fileno()
                clone = self.restore_metals(postgres, expected_snapshot)
                source_before = self.canonical(postgres, self.staged, DATABASE)
                assert clone.canonical == source_before
                replay = self.witness_run(clone.network, target, "replay", source, database=CLONE)
                assert self.canonical(clone.postgres, self.staged, CLONE) == clone.canonical
                assert self.canonical(postgres, self.staged, DATABASE) == source_before
                return clone.proof | {"replay": replay}

        def run(self, *, upgrades, cold_restore, expected_snapshot):
            report = {}
            if upgrades:
                report["0031_through_0032"] = self.lane("0031")[3]
            if upgrades or cold_restore:
                direct = self.lane("0032")
                if upgrades:
                    report["direct_0032"] = direct[3]
            if cold_restore:
                report["cold_restore"] = self.cold_and_replay(direct, expected_snapshot)
            return report

    return MetalRecovery()


def compare_inherited(before, after):
    for key in ("tables", "prior_assets"):
        assert all(after[key][name] == value for name, value in before[key].items()), key
    for name, (value, called) in before["sequences"].items():
        # The checked migrator's three-row upsert allocates one coin identity
        # per input even when the 0033 boundary already has all three rows.
        expected = [value + len(SYMBOLS), True] if name == "coins_id_seq" else [value, called]
        assert after["sequences"][name] == expected, (name, expected, after["sequences"][name])
    if before["metal_roster"]:
        assert after["metal_roster"] == before["metal_roster"]
    else:
        assert {symbol for _, symbol in after["metal_roster"]} == set(SYMBOLS)


def require_snapshot(snapshot, expected):
    if not re.fullmatch(r"[a-f0-9]{64}", snapshot) or (expected is not None and snapshot != expected):
        raise ValueError("exact encrypted snapshot identity required")


def checked_child(revision, database):
    url = urlsplit(os.environ["DATABASE_URL"])
    assert re.fullmatch(r"[a-f0-9]{32}", os.environ["BIRJA_METAL_RECOVERY_ID"])
    assert revision in {"0031", "0032", "0033", "0034"} and database in {DATABASE, CLONE}
    assert (url.scheme, url.hostname, url.port, url.username, url.path, url.query) == (
        "postgresql+asyncpg", "postgres", 5432, "birja_migrator", "/" + database, "",
    )
    assert os.environ.get("ENV") == "prod" and os.environ.get("RESEND_API_KEY") == "synthetic-fixture-only"


async def inspect_ledger(owner, revision):
    from sqlalchemy import text

    result = {"tables": {}, "sequences": {}, "prior_assets": {}}
    async with owner() as db:
        for name in INHERITED + (METALS if revision != "0031" else ()):
            rows = (await db.execute(text(f"SELECT row_to_json(t)::text FROM {name} t ORDER BY 1 LIMIT 2001"))).scalars().all()
            assert len(rows) <= 2000
            result["tables"][name] = {"count": len(rows), "sha256": fingerprint(list(rows))}
        if revision in {"0033", "0034"}:
            rows = (await db.execute(text("""SELECT row_to_json(t)::text
                FROM portfolio_daily_metal_values t ORDER BY 1 LIMIT 2001"""))).scalars().all()
            assert len(rows) <= 2000
            result["tables"]["portfolio_daily_metal_values"] = {
                "count": len(rows), "sha256": fingerprint(list(rows)),
            }
        prior = (await db.execute(text("SELECT id,row_to_json(c)::text FROM coins c WHERE asset_class<>'metal'"))).all()
        result["prior_assets"] = {str(key): fingerprint(row) for key, row in prior}
        roster = (await db.execute(text("SELECT id,symbol FROM coins WHERE asset_class='metal' ORDER BY id"))).all()
        result["metal_roster"] = [list(row) for row in roster]
        names = (await db.execute(text("SELECT sequencename FROM pg_sequences WHERE schemaname='public' ORDER BY 1"))).scalars().all()
        for name in names:
            assert re.fullmatch(r"[a-z][a-z0-9_]*_id_seq", name)
            result["sequences"][name] = list((await db.execute(text(f"SELECT last_value,is_called FROM {name}"))).one())
    return result


async def seed_stock_and_crypto(owner, root):
    """Use a finite synthetic ledger with actual ownership and immutable facts."""
    from sqlalchemy import text

    from app.services.stock_ownership import acquire_stock_gate

    async with owner.begin() as db:
        who, cash = (await db.execute(text("SELECT user_id,cash FROM accounts WHERE id=:p"), {"p": int(root)})).one()
        stock = (await db.execute(text("SELECT coin_id FROM stock_instruments s JOIN coins c ON c.id=s.coin_id WHERE c.symbol='AAPL'"))).scalar_one()
        crypto = (await db.execute(text("SELECT id FROM coins WHERE symbol='BTC'"))).scalar_one()
        await acquire_stock_gate(db, stock)
        args = {"p": int(root), "u": who, "stock": stock, "crypto": crypto}
        for coin, qty, price in ((stock, Decimal(2), Decimal(10)), (crypto, Decimal(".001"), Decimal(50000))):
            cost = qty * price
            cash -= cost
            values = args | {"coin": coin, "qty": qty, "basis": cost, "cash": cash, "key": uuid4(),
                             "price": price, "cash_delta": -cost}
            await db.execute(text("""INSERT INTO holdings(portfolio_id,user_id,coin_id,quantity,cost_basis)
                VALUES (:p,:u,:coin,:qty,:basis)"""), values)
            trade = (await db.execute(text("""INSERT INTO trades
                (portfolio_id,user_id,coin_id,side,input_kind,input_value,quantity,mid_price,price_as_of,
                 exec_price,fee,cash_delta,cash_after,idempotency_key)
                VALUES (:p,:u,:coin,'buy','quantity',:qty,:qty,:price,now(),:price,0,:cash_delta,:cash,:key)
                RETURNING id"""), values)).scalar_one()
            if coin == stock:
                args["trade"] = trade
                args["causal"] = f"fill:{trade}"
        await db.execute(text("""INSERT INTO stock_fill_facts
            (trade_id,portfolio_id,coin_id,user_id,provider_asset_id,symbol,company_name,listing_exchange,
             source,feed,bid,ask,exact_mid,held_after,event_at,collected_at,observed_at,session_date,opens_at,closes_at,authority)
            SELECT id,portfolio_id,coin_id,user_id,'fixture-asset','AAPL','Synthetic Apple','NASDAQ',
                   'alpaca','iex',10,10,10,2,price_as_of,price_as_of,price_as_of,
                   (price_as_of AT TIME ZONE 'UTC')::date,price_as_of-interval '1 hour',
                   price_as_of+interval '1 hour','{}'::jsonb FROM trades WHERE id=:trade"""), args)
        await db.execute(text("""INSERT INTO stock_ownership_movements
            (portfolio_id,coin_id,user_id,sequence,economic_at,recorded_at,quantity,before_quantity,after_quantity,
             before_basis,after_basis,unit_epoch,cause_kind,trade_id,causal_key)
            VALUES (:p,:stock,:u,1,now(),now(),2,0,2,0,20,0,'fill',:trade,:causal)"""), args)
        args["event"] = (await db.execute(text("""INSERT INTO stock_action_events(coin_id,economic_key,first_observed_at)
            VALUES (:stock,'a73a1478-dcb5-4275-9f60-c0ce783edd48',now()) RETURNING id"""), args)).scalar_one()
        args["source"] = (await db.execute(text("""INSERT INTO stock_action_sources(event_id,provider,product,provider_event_id)
            VALUES (:event,'alpaca','actions','phase35-fixture-dividend') RETURNING id"""), args)).scalar_one()
        args["revision"] = (await db.execute(text("""INSERT INTO stock_action_revisions
            (event_id,source_id,ordinal,fingerprint,mutation_kind,observed_at,admission_generation,normalized_terms,classification,reason)
            VALUES (:event,:source,1,repeat('a',64),'snapshot',now(),1,'{}','uncertain','phase35 fixture dividend')
            RETURNING id"""), args)).scalar_one()
        await db.execute(text("UPDATE stock_action_events SET current_revision_id=:revision WHERE id=:event"), args)
        args["entitlement"] = (await db.execute(text("""INSERT INTO stock_dividend_entitlements
            (event_id,portfolio_id,user_id,revision_id,cutoff,cutoff_rule,version,units_basis,unit_epoch,
             last_movement_sequence,eligible_quantity,state,fingerprint)
            VALUES (:event,:p,:u,:revision,now(),'exclusive',1,'shares',0,1,2,'eligible',repeat('b',64)) RETURNING id"""), args)).scalar_one()
        args["cash"] = cash + 1
        await db.execute(text("""INSERT INTO stock_dividend_payments
            (event_id,portfolio_id,coin_id,user_id,revision_id,revision_fingerprint,entitlement_id,entitlement_fingerprint,
             symbol,company_name,cutoff,cutoff_rule,units_basis,unit_epoch,eligible_quantity,rate,ex_date,record_date,
             payable_date,original_amount,recorded_at,cash_after)
            VALUES (:event,:p,:stock,:u,:revision,repeat('a',64),:entitlement,repeat('b',64),'AAPL','Synthetic Apple',now(),
                    'exclusive','shares',0,2,.5,'2026-11-01','2026-11-02','2026-11-10',1,now(),:cash)"""), args)
        await db.execute(text("UPDATE accounts SET cash=:cash WHERE id=:p"), args)
        await db.execute(text("SELECT bind_stock_dividend_launch((clock_timestamp() AT TIME ZONE 'America/New_York')::date)"))


async def collect(scheduler, at):
    import httpx

    from app.services.metal_daily import WORLDSPOTRATE_DAILY_ENDPOINT
    from app.tasks.metal_scheduler import run_metal_cycle

    fields = ("open", "high", "low", "close")
    price = (Decimal("3900.005"), Decimal("51.25"), Decimal("1450.005"))
    payload = io.StringIO(newline="")
    writer = csv.writer(payload)
    writer.writerow(["date", *(f"{name}_{field}" for name in ("gold", "silver", "platinum") for field in fields)])
    offset = int(at != INITIAL) * 2
    for days_before in (2, 1):
        values = [value + offset - (days_before - 1) for value in price]
        writer.writerow([(at.date() - timedelta(days=days_before)).isoformat(),
                         *(number for value in values for number in (value, value + 1, value - 1, value))])
    requests = []

    class CSVStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield payload.getvalue().encode()

    def reply(request):
        assert request.method == "GET" and str(request.url) == WORLDSPOTRATE_DAILY_ENDPOINT
        requests.append(request.method)
        return httpx.Response(200, headers={"Content-Type": "text/csv"}, stream=CSVStream())

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply), trust_env=False) as http:
        result = await run_metal_cycle(sessionmaker=scheduler, http=http, clock=lambda: at)
    assert (result.status, result.accepted, requests) == ("ok", 3, ["GET"])


async def admit(owner):
    from app.db.metal_bootstrap import MetalReviewInput, apply_metal_source_review
    from app.services.metal_qualification import REQUIRED_RECEIPT_FIELDS, REQUIRED_USES

    scopes = {"terms_revision": "phase35-synthetic-daily", "purposes": REQUIRED_USES,
              "receipt_fields": REQUIRED_RECEIPT_FIELDS | {"price_date"},
              "retention_conditions": "Synthetic owned recovery fixture only",
              "retirement_terms": "Discard the isolated fixture after verification"}
    review = MetalReviewInput.model_validate({
        "revision": 1, "source": "worldspotrate", "endpoint": "https://worldspotrate.com/api/data/metals-daily.csv",
        "basis": "utc_daily_composite_close", "terms_url": "https://worldspotrate.com/data/",
        "license_url": "https://creativecommons.org/licenses/by/4.0/", "reviewed_at": INITIAL - timedelta(days=1),
        "valid_until": INITIAL + timedelta(days=14), "withdrawn": False, "scopes": dict.fromkeys(SYMBOLS, scopes),
    })
    async with owner.begin() as db:
        await apply_metal_source_review(await db.connection(), review, now=INITIAL)


async def capture_cycle(scheduler, database, at):
    from app.core.config import SchedulerSettings
    from app.tasks.portfolio_daily_values import DailyValueCursor, run_portfolio_daily_capture

    settings = SchedulerSettings(
        env="prod", database_url=role_url("birja_scheduler", database),
        redis_url="redis://:test-redis@redis:6379/0", database_ssl_ca_file=str(RUNTIME / "ca.crt"),
        portfolio_daily_capture_enabled=True,
    )
    cycle = await run_portfolio_daily_capture(sessionmaker=scheduler, settings=settings,
                                              cursor=DailyValueCursor(), clock=lambda: at)
    assert cycle.status == "ok" and cycle.accepted > 0 and not cycle.rejected
    return cycle.accepted


def role_url(role, database):
    passwords = {"birja_migrator": "fixture-migrator-only", "birja_app": "test-app", "birja_scheduler": "test-scheduler"}
    return f"postgresql+asyncpg://{role}:{passwords[role]}@postgres:5432/{database}"


async def legacy(witness, client, other, outbox, owner, scheduler, database):
    from sqlalchemy import text

    root = await witness.sign_in(client, witness.OWNER, outbox)
    foreign = await witness.sign_in(other, witness.OTHER, outbox)
    await seed_stock_and_crypto(owner, root)
    closed = await witness.new_portfolio(client, "Frozen bond strategy")
    _, due, _, _ = await witness.prepare_settlement(owner, client, root, closed)
    for key in due:
        async with owner() as db:
            issue = (await db.execute(text("SELECT id FROM bond_issues WHERE issue_key=:key"), {"key": key})).scalar_one()
        async with scheduler.begin() as db:
            results = (await db.execute(text("SELECT disposition FROM apply_bond_payments(:issue,:root)"),
                                        {"issue": issue, "root": int(root)})).scalars().all()
            assert results and set(results) == {"posted"}, results
    await witness.payment_evidence(owner, root, due)
    await capture_cycle(scheduler, database, CAPTURE - timedelta(days=1))
    history = await witness.request(client, "GET", f"/api/v2/portfolios/{root}/event-history?limit=100", 200)
    types = {row["asset_type"] for row in history["items"]}
    assert {"stock", "crypto", "bond"} <= types, types
    return {"root": root, "foreign": foreign, "closed": closed, "cookies": dict(client.cookies),
            "history": history["items"]}


async def fills(witness, client, prior):
    from app.services import metal_markets

    temporary = await witness.new_portfolio(client, "Frozen metal strategy")
    proceeds = Decimal(0)
    originals = []
    with patch.object(metal_markets, "metal_clock", return_value=INITIAL):
        for root, symbol, price in (
            *((prior["root"], symbol, price) for symbol, price in zip(SYMBOLS, map(Decimal, ("3900.005", "51.25", "1450.005")), strict=True)),
            (temporary, "XAU", Decimal("3900.005")),
        ):
            path = f"/api/v2/portfolios/{root}/metals/{symbol}/trade"
            order = {"side": "buy", "quantity": "0.01"}
            preview = await witness.request(client, "POST", path + "/preview", 200, json=order, headers=witness.csrf(client))
            request = {**order, "idempotency_key": str(uuid4()), "preview_token": preview["preview_token"]}
            saved = await witness.request(client, "POST", path + "/confirm", 201, json=request, headers=witness.csrf(client))
            assert Decimal(saved["quantity_after"]) == Decimal(order["quantity"])
            debit = (Decimal(order["quantity"]) * price).quantize(Decimal(".01"), rounding=ROUND_HALF_EVEN)
            assert Decimal(saved["cash_delta"]) == -debit
            assert Decimal(saved["cash_after"]) == Decimal(saved["cash_before"]) - debit
            assert saved["mark"]["price_date"] == (INITIAL.date() - timedelta(days=1)).isoformat()
            if root == prior["root"]:
                proceeds += debit
                originals.append({"path": path, "request": request, "receipt": saved})
    return prior | {"frozen_metal": temporary, "originals": originals, "cash_debit": str(proceeds)}


async def private_views(witness, client, root):
    from app.services import portfolio, portfolio_daily_values

    class FixtureDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return LATER.astimezone(tz) if tz is not None else LATER.replace(tzinfo=None)

    path = f"/api/v2/portfolios/{root}"
    with patch.object(portfolio, "datetime", FixtureDatetime):
        holdings = await witness.request(client, "GET", path, 200)
    history = await witness.request(client, "GET", path + "/event-history?limit=100", 200)
    metals = await witness.request(client, "GET", path + "/event-history?asset=metal&limit=100", 200)
    with patch.object(portfolio_daily_values, "datetime", FixtureDatetime):
        daily = await witness.request(client, "GET", "/api/v2/portfolios/value-history", 200)
    return {"portfolio": holdings, "all_history": history, "metal_history": metals, "daily": daily}


async def capture(witness, client, owner, scheduler, prior, database):
    from sqlalchemy import text

    await capture_cycle(scheduler, database, CAPTURE)
    await witness.request(client, "DELETE", f"/api/v2/portfolios/{prior['frozen_metal']}", 200,
                          headers=witness.csrf(client), json={"intent_key": str(uuid4()),
                              "confirmation_name": "Frozen metal strategy", "policy_version": "freeze_at_closure_v1"})
    await collect(scheduler, LATER)
    await witness.request(client, "GET", f"/api/v2/portfolios/{prior['frozen_metal']}", 404)
    await witness.request(client, "GET", f"/api/v2/portfolios/{prior['foreign']}", 404)
    async with owner() as db:
        actual = (await db.execute(text("""SELECT d.portfolio_id,c.symbol,m.quantity,m.cost_basis,m.current_value,
                o.price_date,a.closed_at IS NOT NULL
            FROM portfolio_daily_metal_values m JOIN portfolio_daily_values d ON d.id=m.daily_value_id
            JOIN coins c ON c.id=m.coin_id JOIN accounts a ON a.id=d.portfolio_id
            JOIN metal_observations o ON o.id=m.observation_id WHERE d.utc_day=:day
            ORDER BY d.portfolio_id,c.symbol"""), {"day": CAPTURE.date()})).all()
    rows = json.loads(json.dumps([list(row) for row in actual], default=str))
    assert {(str(row[0]), row[1], row[-1]) for row in rows} == {
        *((str(prior["root"]), symbol, False) for symbol in SYMBOLS), (str(prior["frozen_metal"]), "XAU", True),
    }, rows
    assert all(Decimal(row[2]) == Decimal("0.01") and Decimal(row[3]) > 0 and Decimal(row[4]) > 0
               and row[5] == (INITIAL.date() - timedelta(days=1)).isoformat() for row in rows)
    views = await private_views(witness, client, prior["root"])
    assert len(views["metal_history"]["items"]) == len(SYMBOLS)
    assert all(item in views["all_history"]["items"] for item in prior["history"])
    return prior | {"views": views, "check": {"new_metal_daily_rows": len(rows), "rows_sha256": fingerprint(rows),
                    "portfolio_sha256": fingerprint(views), "frozen_metal_daily_rows": 1}}


async def replay(witness, client, prior):
    assert await private_views(witness, client, prior["root"]) == prior["views"]
    await witness.request(client, "GET", f"/api/v2/portfolios/{prior['frozen_metal']}", 404)
    await witness.request(client, "GET", f"/api/v2/portfolios/{prior['foreign']}", 404)
    for trade in prior["originals"]:
        request = trade["request"]
        original = await witness.request(client, "GET", trade["path"] + "/receipts/" + request["idempotency_key"], 200)
        assert original == trade["receipt"], "restored immutable receipt lookup differs from the original"
        same = await witness.request(client, "POST", trade["path"] + "/confirm", 200,
                                    headers=witness.csrf(client), json=request)
        assert same == trade["receipt"], "original receipt changed after the encrypted restore"
    assert await private_views(witness, client, prior["root"]) == prior["views"]
    return {"preserved_originals": len(prior["originals"]), "private_views_sha256": fingerprint(prior["views"]),
            "additional_ledger_effects": 0}


async def run_child(name, revision, database, prior):
    import bond_witness as witness
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings
    from app.db.connection import database_connect_args
    from app.db.portfolio_migrate import require_migrator
    from app.db.schema_contract import require_schema

    checked_child(revision, database)
    witness.database_url = role_url
    settings = get_settings()
    roles = ("birja_app", "birja_scheduler") if name == "replay" else ("birja_migrator", "birja_app", "birja_scheduler")
    engines = {role: create_async_engine(role_url(role, database), connect_args=database_connect_args(settings))
               for role in roles}
    try:
        for role, engine in engines.items():
            async with engine.begin() as conn:
                assert tuple((await conn.execute(text(ROLE_PROBE))).one()) == (revision, role, role, True, True)
                if role == "birja_migrator" and database == DATABASE:
                    assert await require_migrator(conn) == revision
                elif role != "birja_migrator":
                    assert await require_schema(conn, consumer="portfolio_daily" if role == "birja_scheduler" else "portfolio") == revision
        if name == "replay":
            async with witness.app_clients(database) as (client, _, __):
                client.cookies.update(prior["cookies"])
                return await replay(witness, client, prior)
        owner = async_sessionmaker(engines["birja_migrator"], expire_on_commit=False)
        scheduler = async_sessionmaker(engines["birja_scheduler"], expire_on_commit=False)
        if name == "inspect":
            return await inspect_ledger(owner, revision)
        async with witness.app_clients(database) as (client, other, outbox):
            if name == "legacy":
                return await legacy(witness, client, other, outbox, owner, scheduler, database)
            client.cookies.update(prior["cookies"])
            if name == "metals":
                await admit(owner)
                await collect(scheduler, INITIAL)
                return await fills(witness, client, prior)
            if name == "capture":
                return await capture(witness, client, owner, scheduler, prior, database)
    finally:
        for engine in engines.values():
            await engine.dispose()
    raise ValueError("unsupported fixture operation")


if __name__ == "__main__":
    sys.path.insert(0, "/app")
    print(json.dumps(asyncio.run(run_child(*sys.argv[1:], json.load(sys.stdin))), sort_keys=True))
