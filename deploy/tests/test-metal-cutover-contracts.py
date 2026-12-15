#!/usr/bin/env python3
"""Exercise the metals controller on local, owned fixtures."""

import copy
from contextlib import nullcontext, redirect_stdout
from decimal import Decimal
import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]


def load_stage():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("metal_stage", ROOT / "deploy/metal-release-stage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NOW = datetime(2026, 12, 8, 0, 30, tzinfo=timezone.utc)
SOURCE = "a" * 40


def request():
    return {
        "format": 1,
        "approved_host": socket.gethostname(),
        "release": SOURCE,
        "hosted_run_id": 345,
        "archive_sha256": "a" * 64,
        "receipt_sha256": "b" * 64,
        "previous_archive_sha256": "c" * 64,
        "previous_ops_sha256": "d" * 64,
        "previous_release": "b" * 40,
        "previous_revision": "0031",
        "previous_collection_enabled": False,
        "prod_env_sha256": "e" * 64,
        "review_sha256": "f" * 64,
        "review_revision": 1,
        "review_digest": "0" * 64,
        "maintenance_start": "2026-12-08T00:15:00Z",
        "maintenance_end": "2026-12-08T03:45:00Z",
        "volumes": {
            name: {
                kind: {"name": f"{name}-{kind}", "created_at": "2026-12-07T10:00:00Z",
                       "driver": "local", "scope": "local"}
                for kind in ("original", "candidate")
            }
            for name in ("pgdata", "redisdata")
        },
    }


class RequestContracts(unittest.TestCase):
    def test_predecessor_retained_hba_requires_exact_current_images(self):
        stage = load_stage()
        approved = {"postgres": "sha256:" + "a" * 64, "redis": "sha256:" + "b" * 64}
        binding = {"project": "birja-prod", "volumes": request()["volumes"]}
        module = SimpleNamespace(images=lambda: approved, check_running=Mock())
        images = approved.copy()
        with patch.object(stage.ops, "inspect_service", side_effect=lambda service: {"Image": images[service]}):
            stage.require_predecessor_datastores(module, binding)
            module.check_running.assert_called_once_with(binding, before_upgrade=True)
            module.check_running.reset_mock()
            for service, image in approved.items():
                with self.subTest(service=service):
                    images[service] = "sha256:" + "c" * 64
                    with self.assertRaises(ValueError):
                        stage.require_predecessor_datastores(module, binding)
                    module.check_running.assert_not_called()
                    images[service] = image
            module.check_running.side_effect = ValueError("retained policy mismatch")
            with self.assertRaisesRegex(ValueError, "retained policy mismatch"):
                stage.require_predecessor_datastores(module, binding)

    def test_preflight_refuses_unapproved_host_before_transport(self):
        stage = load_stage()
        with (patch.object(stage.os, "geteuid", return_value=0),
              patch.object(stage.ops, "read_record", return_value=request() | {"approved_host": "another-host"}),
              patch.object(stage, "verify_hosted") as verify,
              patch.object(stage, "read_predecessor_tools") as predecessor):
            with self.assertRaises(ValueError):
                stage.preflight(SOURCE)
            verify.assert_not_called()
            predecessor.assert_not_called()

    def test_exact_host_source_maintenance_and_independent_volume_pairs(self):
        stage = load_stage()
        approved = request()
        self.assertEqual(stage.validate_request(approved, SOURCE, socket.gethostname()), approved)
        for invalid in (
            approved | {"approved_host": "another-host"},
            approved | {"release": "b" * 40},
            approved | {"previous_revision": "0032"},
            approved | {"clock": "2026-12-08"},
            approved | {"maintenance_end": "2026-12-10T00:00:00Z"},
        ):
            with self.assertRaises(ValueError):
                stage.validate_request(invalid, SOURCE, socket.gethostname())
        duplicate = copy.deepcopy(approved)
        duplicate["volumes"]["pgdata"]["candidate"] = duplicate["volumes"]["pgdata"]["original"]
        with self.assertRaises(ValueError):
            stage.validate_request(duplicate, SOURCE, socket.gethostname())

    def test_route_dispatch_requires_the_explicit_metal_operation(self):
        shell = (ROOT / "deploy/deploy-entrypoint.sh").read_text()
        self.assertIn("['--approved-operation', 'metal-0033-cutover', '--tested-source']", shell)
        self.assertIn("['--approved-operation', 'stock-0034-cutover', '--tested-source']", shell)
        self.assertIn("'deploy/metal-release-stage.py'", shell)
        self.assertIn("['--approved-operation', 'bond-0031-cutover', '--tested-source']", shell)
        self.assertIn("['--approved-operation', 'bond-0031-runtime-update', '--tested-source']", shell)
        self.assertIn("'--dividend-status'", shell)

    def test_stock_cutover_requires_serving_metals_and_can_start_at_any_hour(self):
        stage = load_stage()
        value = request() | {
            "previous_revision": "0033", "previous_collection_enabled": True,
            "maintenance_start": "2026-12-14T23:55:00Z", "maintenance_end": "2026-12-15T00:40:00Z",
        }
        self.assertEqual(stage.validate_request(value, SOURCE, socket.gethostname(), stock=True), value)
        runtime_update = value | {"previous_revision": "0034"}
        self.assertEqual(stage.validate_request(runtime_update, SOURCE, socket.gethostname(), stock=True), runtime_update)
        self.assertEqual(stage.successor_revision(runtime_update), "0034")
        with (patch.object(stage.ops, "verify_recovery") as verify,
              patch.object(stage.ops, "load_module")):
            previous, _ = stage.read_predecessor_tools(runtime_update)
            verify.assert_called_once_with(previous, version=12)
        for invalid in (value | {"previous_collection_enabled": False}, request()):
            with self.assertRaises(ValueError):
                stage.validate_request(invalid, SOURCE, socket.gethostname(), stock=True)
        with self.assertRaises(ValueError):
            stage.validate_request(value, SOURCE, socket.gethostname())

    def test_candidate_config_uses_a_separate_network_and_pinned_volume_pair(self):
        stage = load_stage()
        spec = importlib.util.spec_from_file_location("metal_compose", ROOT / "deploy/tests/test-metal-compose.py")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        env = {key: os.environ[key] for key in ("PATH", "HOME")}
        env.update(fixture.FIXTURE | {
            "BIRJA_APP_DIR": str(ROOT), "BIRJA_OPS_DIR": str(ROOT),
            "BIRJA_MIGRATOR_CONTEXT": str(ROOT / "backend"), "METAL_COLLECTION_ENABLED": "true",
        })
        with tempfile.TemporaryDirectory(prefix="birja-metal-projection-") as temp:
            volume = Path(temp) / "volumes.json"
            networks = Path(temp) / "networks.yml"
            volumes = stage.ops.binding_overlay({"volumes": request()["volumes"]})
            volume.write_text(json.dumps({"volumes": volumes}))
            networks.write_bytes(stage.CANDIDATE_NETWORKS)
            raw = subprocess.check_output([
                "docker", "compose", "--project-name", stage.PROJECT, "--env-file", "/dev/null",
                "-f", str(ROOT / "docker-compose.prod.yml"), "-f", str(ROOT / "deploy/db-security.compose.yml"),
                "-f", volume, "-f", networks, "--profile", "migrate", "config", "--format", "json",
            ], cwd=ROOT, env=env, timeout=20)
        config = json.loads(raw)
        self.assertEqual(config["name"], stage.PROJECT)
        self.assertEqual(config["volumes"], volumes)
        self.assertFalse(config["services"]["backend"].get("ports"))
        self.assertEqual(config["services"]["scheduler"]["environment"]["METAL_COLLECTION_ENABLED"], "true")
        self.assertTrue(config["networks"]["data"]["internal"])
        self.assertFalse(config["networks"]["app"].get("ipam"))
        for name, network in config["networks"].items():
            self.assertEqual(network["name"], f"{stage.PROJECT}_{name}")


def stage_report(at=NOW):
    deadline = datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)
    return {
        "checked_at": at.isoformat(), "ready": True, "schema_revision": "0033",
        "collection_enabled": True, "trade_valid_until": deadline.isoformat(),
        "review": {"source": "worldspotrate", "digest": "0" * 64, "revision": 1,
                   "valid_until": "2026-12-10T00:00:00Z"},
        "collection": {"can_advance": True, "current_slot": 1, "next_slot": 1,
                       "next_slot_at": at.isoformat(), "slots": []},
        "markets": [
            {"symbol": symbol, "eligible": True, "trade_valid_until": deadline.isoformat(),
             "observation_review_revision": 1,
             "mark": {"quote_id": str(index), "price_date": "2026-12-07", "price": price}}
            for index, (symbol, price) in enumerate((("XAU", "4000.00"), ("XAG", "45.00"), ("XPT", "1500.00")), 1)
        ],
    }


class AdmissionContracts(unittest.TestCase):
    def test_stock_cutover_uses_existing_metal_marks(self):
        stage = load_stage()
        driver = object.__new__(stage.MetalCutover)
        driver.request = request() | {"previous_revision": "0033", "previous_collection_enabled": True}
        driver.assert_candidate = Mock()
        driver.candidate = Mock()
        driver.scheduler_status = Mock(return_value=stage_report() | {"schema_revision": "0034"})
        with patch.object(stage, "now", return_value=NOW):
            result = driver.admit({})
        self.assertEqual(set(result["quotes"]), stage.SYMBOLS)
        driver.assert_candidate.assert_called_once_with()
        driver.candidate.assert_not_called()

    def test_daytime_admission_spends_one_host_claim_before_collection(self):
        stage = load_stage()
        start = NOW.replace(hour=10, minute=0)
        end = start + timedelta(minutes=45)
        approved = request() | {
            "maintenance_start": start.isoformat(), "maintenance_end": end.isoformat(),
        }
        stage.validate_request(approved, SOURCE, socket.gethostname())
        with self.assertRaises(ValueError):
            stage.validate_request(
                approved | {"maintenance_end": (end + timedelta(days=1)).isoformat()},
                SOURCE, socket.gethostname(),
            )
        before = stage_report(start)
        before["ready"] = False
        before["refusals"] = ["market_unavailable"]
        before["collection"]["current_slot"] = None
        for market in before["markets"]:
            market["mark"] = None
        with self.assertRaises(ValueError):
            stage.claim_initial_day(before, end, (start, end))
        after = stage_report(start) | {"initial_collection_completed": True}
        after["collection"]["current_slot"] = None
        with tempfile.TemporaryDirectory() as temp:
            driver = stage.MetalCutover.__new__(stage.MetalCutover)
            driver.request = approved
            driver.state = Path(temp)
            driver.owner = "a" * 64
            driver.backup = SimpleNamespace(atomic=lambda path, value: path.write_bytes(stage.ops.encode(value)))
            driver.assert_candidate = Mock()
            driver.remaining = Mock(return_value=100)
            driver.scheduler_status = Mock(return_value=before)
            driver.save = Mock()
            path = driver.state / "collection.json"
            attempts = []

            def candidate(*args, **_):
                if "--collect-initial" not in args:
                    return b""
                attempts.append(args)
                self.assertEqual(args[-4:], ("--maintenance-start", start.isoformat(),
                                             "--maintenance-end", end.isoformat()))
                self.assertEqual(json.loads(path.read_bytes())[start.date().isoformat()]["1"]["status"],
                                 "uncertain")
                return stage.ops.encode(after)

            driver.candidate = candidate
            with (patch.object(stage, "now", return_value=start),
                  patch.object(stage, "reviewed_source", return_value=b"synthetic"),
                  patch.object(stage.ops, "read_record", side_effect=lambda file: json.loads(file.read_bytes()))):
                record = {}
                result = driver.admit(record)
                self.assertEqual(set(result["quotes"]), stage.SYMBOLS)
                self.assertTrue(record["claim"]["initial"])
                self.assertEqual(json.loads(path.read_bytes())[start.date().isoformat()]["1"]["status"],
                                 "complete")
                with self.assertRaises(ValueError):
                    driver.admit({})
                self.assertEqual(len(attempts), 1)

                path.unlink()
                after.clear()
                after.update(ready=False, refusals=["provider_rate_limited"])
                refused = {}
                with self.assertRaisesRegex(ValueError, "initial metal collection refused"):
                    driver.admit(refused)
                self.assertEqual(refused["initial_collection_refusal"], "provider_rate_limited")
                self.assertEqual(json.loads(path.read_bytes())[start.date().isoformat()]["1"]["status"],
                                 "uncertain")
                with self.assertRaises(ValueError):
                    driver.admit({})
                self.assertEqual(len(attempts), 2)

    def test_candidate_migration_applies_reviewed_role_bootstrap(self):
        stage = load_stage()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            passwords = {"app": "a" * 64, "scheduler": "b" * 64, "migrator": "c" * 64}
            paths = {}
            for role, password in passwords.items():
                file = root / role
                file.write_text(password)
                paths[Path("/etc/birja") / role] = file
            grants = ROOT / "deploy/db/bootstrap-roles.sql"
            configure = ROOT / "deploy/configure-db.sh"
            paths.update({grants: grants, configure: configure})
            collation_sql = subprocess.check_output(["/bin/bash", configure, "--print-collation-preflight"])
            driver = object.__new__(stage.MetalCutover)
            driver.ops = ROOT
            driver.runtime = "approved-runtime"
            driver.lock = object()
            driver.assert_candidate = Mock()
            driver.candidate_config = Mock(return_value=(["compose"], {}, "posture"))
            driver.candidate = Mock(side_effect=[b"", b"collation_ok\n", b""])
            driver.remaining = Mock(return_value=100)

            with (patch.object(stage.ops, "protected", side_effect=lambda path, **_: paths[path]),
                  patch.object(stage, "revision", return_value="0033")):
                self.assertEqual(driver.migrate({}), {"revision": "0033", "runtime_image": driver.runtime})
                migration, collation, bootstrap = driver.candidate.call_args_list
                self.assertEqual(migration.args[-3:], ("python", "-m", "app.db.portfolio_migrate"))
                self.assertEqual(bootstrap.args, ("exec", "-T", "postgres", "psql", "-XqAt", "-v",
                                                  "ON_ERROR_STOP=1", "-U", "birja", "-d", "birja"))
                self.assertEqual(collation.args, bootstrap.args)
                self.assertEqual(collation.kwargs, {"data": collation_sql, "timeout": 15})
                payload = bootstrap.kwargs["data"].decode()
                self.assertTrue(payload.startswith("\\set apply 'true'\n"))
                self.assertTrue(payload.endswith(grants.read_text()))
                for role, password in passwords.items():
                    self.assertIn(f"\\set {role}_password '{password}'\n", payload)
                self.assertEqual(bootstrap.kwargs["timeout"], 100)

                driver.candidate.reset_mock()
                driver.candidate.side_effect = None
                driver.candidate.return_value = b"collation_blocked\n"
                with self.assertRaises(ValueError):
                    driver.configure_candidate_roles()
                driver.candidate.assert_called_once_with(*collation.args, **collation.kwargs)

                driver.candidate.reset_mock()
                driver.candidate.return_value = b"collation_ok\n"
                paths[Path("/etc/birja/scheduler")].write_text("invalid")
                with self.assertRaises(ValueError):
                    driver.configure_candidate_roles()
                driver.candidate.assert_called_once_with(*collation.args, **collation.kwargs)

    def test_candidate_rejects_stale_incomplete_or_different_review(self):
        stage = load_stage()
        report = stage_report()
        self.assertEqual(len(stage.admission(report, request(), NOW)["quotes"]), 3)
        for invalid, at in (
            (report, NOW + timedelta(minutes=5)),
            (report | {"markets": report["markets"][:-1]}, NOW),
            (report | {"review": report["review"] | {"digest": "1" * 64}}, NOW),
            (report | {"trade_valid_until": NOW.isoformat()}, NOW),
        ):
            with self.assertRaises(ValueError):
                stage.admission(invalid, request(), at)

    def test_discarded_success_and_unknown_attempt_do_not_restore_budget(self):
        stage = load_stage()
        ledger = {}
        stage.reserve_day(ledger, "2026-12-08", 1, "a" * 64)
        with self.assertRaises(ValueError):
            stage.reserve_day(ledger, "2026-12-08", 2, "b" * 64)
        stage.resolve_day(ledger, "2026-12-08", 1, "a" * 64, "complete")
        for slot in (1, 2):
            with self.assertRaises(ValueError):
                stage.reserve_day(ledger, "2026-12-08", slot, "b" * 64)
        stage.reserve_day(ledger, "2026-12-09", 1, "b" * 64)
        stage.resolve_day(ledger, "2026-12-09", 1, "b" * 64, "failed")
        with self.assertRaises(ValueError):
            stage.reserve_day(ledger, "2026-12-09", 1, "c" * 64)
        stage.reserve_day(ledger, "2026-12-09", 2, "c" * 64)

    def test_slot_must_match_the_actual_clock_checked_again_before_dispatch(self):
        stage = load_stage()
        report = stage_report(NOW.replace(hour=3, minute=54, second=59))
        self.assertEqual(stage.claim_slot(report, NOW.replace(hour=3, minute=54, second=59)), ("2026-12-08", 1))
        with self.assertRaises(ValueError):
            stage.claim_slot(report, NOW.replace(hour=3, minute=55))


class ControllerContracts(unittest.TestCase):
    def test_selected_route_rolls_back_before_intent_and_preserves_writes_after_intent(self):
        for scenario in ("complete", "refused", "deadline", "expired-fence", "partial-predecessor", "interrupted"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                self.rehearse(Path(temporary), scenario)

    def rehearse(self, root, scenario):
        stage = load_stage()
        ops = stage.ops
        driver = stage.MetalCutover.__new__(stage.MetalCutover)
        driver.request = request()
        driver.source = SOURCE
        driver.runtime = "sha256:" + "1" * 64
        driver.original_recovery = root / ("b" * 64)
        driver.original_ops = root / "prior-ops"
        driver.ops = root / "next-ops"
        driver.deadline = time.monotonic() + 3600
        driver.recovery_deadline = None
        successor = root / driver.request["archive_sha256"]
        driver.archive = root / "recovery.tar.gz"
        driver.binding = {"format": 1, "project": "birja-prod", "volumes": driver.request["volumes"]}
        original = copy.deepcopy(driver.binding)
        for volumes in original["volumes"].values():
            volumes["candidate"], volumes["original"] = volumes["original"], volumes["candidate"]
        bindings, overlay, config_path = (root / name for name in ("bindings", "overlay", "backup"))
        raw_binding = (json.dumps(original, indent=2) + "\n").encode()
        bindings.write_bytes(raw_binding)
        overlay.write_bytes(ops.encode(original))
        old_manifest, new_manifest = (path / "MANIFEST.json" for path in (driver.original_ops, driver.ops))
        for manifest in (old_manifest, new_manifest):
            manifest.parent.mkdir()
            manifest.write_bytes(ops.encode({"ops": manifest.parent.name}))
        material = root / "stable"
        material.write_bytes(b"fixture recovery input")
        prior_images = dict.fromkeys(ops.WRITERS, "sha256:" + "2" * 64)
        previous_config = {"release": driver.request["previous_release"], "quota": {},
                           "recovery_files": list(map(str, (bindings, old_manifest, material)))}
        config_path.write_bytes(ops.encode(previous_config))
        config = lambda: ops.decode(config_path.read_bytes())
        with patch.object(ops, "protected", side_effect=lambda path, **_: path):
            current_backup = ops.load_module("fixture_metals_backup", ROOT / "deploy/backup-snapshot.py")
        volume_module = SimpleNamespace(
            read_bindings=lambda: ops.decode(bindings.read_bytes()),
            overlay_value=lambda binding: binding,
            check_running=Mock(), inspect_volumes=lambda _: {},
        )
        current = {"ops": driver.original_ops, "recovery": driver.original_recovery}
        writers = {"opened": False}
        active = []
        record = {"writes_may_have_started": False, "steps": {}}
        driver.lock = SimpleNamespace(fileno=lambda: 9)

        def dc(release, *argv, **options):
            if argv[0] == "up" and set(ops.WRITERS) <= set(argv):
                active.append((release, driver.resume_marker, volume_module.read_bindings()))
                writers["opened"] = True
                if scenario in ("interrupted", "partial-predecessor") and len(active) == 1:
                    raise ValueError("owned signal after writer launch")
            return b""

        def activate(*_, **kwargs):
            self.assertTrue(writers["opened"])
            self.assertEqual(config()["release"], driver.source)
            self.assertEqual(config()["recovery_files"], list(map(str, (bindings, new_manifest, material))))
            self.assertEqual(kwargs["transition"]["backup_config_sha256"], current_backup.config_digest(config()))
            current["recovery"] = successor
            return successor

        def fenced(_):
            record["fence_intent"] = {"original_routes": {str(path): path.read_bytes().hex()
                                                          for path in (bindings, overlay)},
                                      "writer_images": prior_images}
            return {}

        def save(value):
            if value["writes_may_have_started"]:
                self.assertEqual(value["opening_intent"], ops.hash_json(value["writer_admission"]))
            driver.resume_marker = value["writes_may_have_started"]

        driver.save = save
        driver.assert_lock = lambda: None
        driver.remaining = lambda *, recovery=False: 60 if recovery or scenario != "deadline" else 0.1
        driver.candidate = lambda *_, **__: b""
        driver.assert_candidate = lambda: None
        driver.writers_stopped = lambda: self.assertFalse(writers["opened"])
        driver.dc = dc
        driver.mounted_datastores = lambda _: {}
        driver.check_selected_posture = lambda _: self.assertEqual(volume_module.read_bindings(), driver.binding)
        driver.new_images = driver.old_images = root / "images"
        driver.old_images.write_bytes(ops.encode({"services": {
            service: {"image": image, "pull_policy": "never"} for service, image in prior_images.items()}}))
        driver.restore_context = lambda _: None
        driver.switch_source = lambda _: None
        driver.activate_ops = lambda target: current.update(ops=target)
        driver.shell_control = lambda *_, **__: b""
        driver.backup = SimpleNamespace(load_config=lambda _: config(), config_digest=current_backup.config_digest,
                                        atomic=lambda path, value: path.write_bytes(ops.encode(value)))
        driver.restore = SimpleNamespace(backup_module=lambda: current_backup, activate_staged=activate)
        good = stage_report()
        driver.scheduler_status = lambda *, candidate=True: (
            good if candidate or scenario not in ("refused", "partial-predecessor") else good | {"ready": False}
        )
        driver.fence = fenced
        driver.copy_original = driver.migrate = lambda _: {}
        frozen = root / "frozen"
        frozen.mkdir()
        (frozen / "ledger").write_bytes(b"checked original database bytes")
        if scenario == "deadline":
            def copied(ledger):
                ledger["cold_originals"] = {"pgdata": ops.filesystem_evidence(frozen)}
                return {}

            driver.copy_original = copied
            driver.migrate = lambda _: driver.maintenance_command(
                [sys.executable, "-c", "from time import sleep; sleep(3)"],
                env={"PATH": os.defpath}, timeout=120)
        canonical = {"checked": "original ledger"}
        (root / "frontend").mkdir()
        (root / "frontend" / "index.html").write_bytes(b"checked frontend")
        driver.verify_original = lambda _: {"canonical_sha256": ops.hash_json(canonical)}
        driver.canonical_original = lambda *_, **__: canonical
        driver.verify_serving = lambda _: {"runtime_ready": True}
        driver.admit = lambda _: stage.admission(good, driver.request, NOW)

        def module(name, _):
            if name == "metal_successor_backup":
                return SimpleNamespace(recovery_binding=lambda *_, **__: {"bundle_sha256": successor.name},
                                       load_config=lambda _: config())
            return volume_module

        with (patch.object(ops, "BINDINGS", bindings), patch.object(ops, "VOLUME_OVERLAY", overlay),
              patch.object(ops, "BACKUP_CONFIG", config_path), patch.object(stage, "now", return_value=NOW),
              patch.object(ops, "protected", side_effect=lambda path, **_: path),
              patch.object(ops, "load_module", side_effect=module),
              patch.object(ops, "read_record", side_effect=lambda path: ops.decode(path.read_bytes())),
              patch.object(ops, "selected_paths", return_value={"pgdata": (frozen, root / "candidate")}),
              patch.object(ops, "current_release", side_effect=lambda path: current[path.name]),
              patch.object(ops, "container_ids", side_effect=lambda name: [name] if (
                  scenario == "partial-predecessor" and writers["opened"] and name == "backend") else []),
              patch.object(ops, "inspect_service", return_value={"State": {"Running": True},
                  "Image": prior_images["backend"], "Config": {"Env": ["ENV=prod"]}}) as inspect_writer,
              tempfile.TemporaryFile() as lock, patch.object(stage, "predecessor", return_value=(
                  original, {}, {"backend": {"ENV": "prod"}}, {}, previous_config)),
              patch.object(current_backup, "private_file", side_effect=Path)):
            driver.lock = lock
            driver.prepare = lambda _: {"original_binding": original,
                                        "original_config_sha256": current_backup.config_digest(config()),
                                        "frontend": str(root / "frontend"),
                                        "frontend_sha256": ops.hash_json(ops.filesystem_evidence(root / "frontend"))}
            if scenario == "expired-fence":
                record["steps"]["prepare"] = driver.prepare(record)
                driver.fence(record)
                del driver.remaining
                with patch.object(stage, "now", return_value=NOW + timedelta(days=3)):
                    with self.assertRaises(ValueError):
                        driver.remaining()
                    driver.resume_predecessor(record)
                self.assertIsNone(driver.recovery_deadline)
            elif scenario != "complete":
                with self.assertRaises((ValueError, subprocess.TimeoutExpired)):
                    ops.supervise(driver, record, budget=driver.stage_budget)
            else:
                ops.supervise(driver, record, budget=driver.stage_budget)
            if scenario == "partial-predecessor":
                self.assertTrue(record["original_writers_reopen_pending"])
                self.assertNotIn("original_reopened", record)
                inspect_writer.return_value["Image"] = driver.runtime
                with self.assertRaises(ValueError):
                    driver.resume_predecessor(record)
                self.assertEqual(len(active), 1)
                inspect_writer.return_value["Image"] = prior_images["backend"]
                driver.resume_predecessor(record)
                self.assertEqual(active, [(driver.original_ops, False, original)] * 2)
                self.assertTrue(record["original_reopened"])
                self.assertEqual(config(), previous_config)
                return
            if scenario in ("refused", "deadline", "expired-fence"):
                self.assertEqual(bindings.read_bytes(), raw_binding)
                self.assertEqual(config(), previous_config)
                self.assertEqual(active, [(driver.original_ops, False, original)])
                self.assertFalse(record["writes_may_have_started"])
                self.assertEqual(current["recovery"], driver.original_recovery)
                self.assertTrue(record["original_reopened"])
                return
            if scenario == "interrupted":
                self.assertEqual(current["recovery"], driver.original_recovery)
                with patch.object(stage, "now", return_value=NOW + timedelta(days=3)):
                    ops.supervise(driver, record, budget=driver.stage_budget)
            self.assertTrue(all(entry == (driver.ops, True, driver.binding) for entry in active))
            self.assertEqual(current["recovery"], successor)
            self.assertEqual(record["steps"]["select_recovery"]["archive_sha256"], successor.name)
            material.write_bytes(b"changed input")
            with self.assertRaises(ValueError):
                driver.select_recovery(record)

    def test_maintenance_deadline_stops_the_owned_child(self):
        stage = load_stage()
        driver = stage.MetalCutover.__new__(stage.MetalCutover)
        driver.assert_lock = lambda: None
        driver.remaining = lambda: 0.05
        with tempfile.TemporaryFile() as lock:
            driver.lock = lock
            with self.assertRaises(subprocess.TimeoutExpired):
                driver.maintenance_command([sys.executable, "-c", "from time import sleep; sleep(3)"],
                                           env={"PATH": os.defpath}, timeout=120)

    def test_completed_cutover_reports_fresh_readiness(self):
        stage = load_stage()
        old = {"steps": {"select_recovery": {}, "verify_serving": {"trading_ready": True}}}
        driver = Mock(state=Path("/synthetic"), owner="owned", receipt=Path("/synthetic/receipt"))
        driver.record.return_value = old
        driver.verify_serving.return_value = {"trading_ready": False}
        backup = Mock()
        backup.acquire_operation_lock.return_value = nullcontext()
        with (patch.object(stage, "read_request", return_value=request()),
              patch.object(stage, "verify_hosted", return_value=(None, None, None, None)),
              patch.object(stage, "read_predecessor_tools", return_value=(None, backup)),
              patch.object(stage, "MetalCutover", return_value=driver),
              patch.object(stage.ops, "digest", return_value="a" * 64),
              patch.object(stage.ops, "supervise") as supervise,
              redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as stopped):
            stage.cutover(SOURCE, None, None)
        self.assertEqual(stopped.exception.code, 1)
        self.assertFalse(json.loads(output.getvalue())["trading_ready"])
        self.assertTrue(old["steps"]["verify_serving"]["trading_ready"])
        supervise.assert_not_called()


def sample_fills():
    cash = Decimal("10000.00")
    legs = []
    for symbol, name, price in (("XAU", "Gold", "4000.00"), ("XAG", "Silver", "45.00"),
                                ("XPT", "Platinum", "1500.00")):
        mark = {"quote_id": str(len(legs) + 1), "price": price, "price_date": "2026-12-07",
                "observed_at": "2026-12-07T00:00:00Z", "published_at": "2026-12-08T00:20:00Z",
                "source": "worldspotrate", "mode": "daily_reference", "basis": "utc_daily_composite_close"}
        for side in ("buy", "sell"):
            delta = (Decimal(price) * Decimal("0.001")).quantize(Decimal("0.01"))
            if side == "buy":
                delta = -delta
            trade_id = len(legs) + 1
            receipt = {
                "trade_id": str(trade_id), "portfolio_id": "12", "idempotency_key": f"00000000-0000-4000-8000-{trade_id:012d}",
                "symbol": symbol, "name": name, "side": side, "quantity": "0.001", "cash_before": str(cash),
                "cash_delta": str(delta), "cash_after": str(cash + delta),
                "quantity_before": "0.000" if side == "buy" else "0.001",
                "quantity_after": "0.001" if side == "buy" else "0.000",
                "executed_at": f"2026-12-08T00:30:{trade_id:02d}Z", "mark": mark,
            }
            history = {"id": f"metal_trade:{trade_id}", "kind": "metal_trade", "asset_type": "metal", "symbol": symbol,
                       "name": name, "side": side, "quantity": receipt["quantity"], "cash_delta": str(delta),
                       "filled_at": receipt["executed_at"], "recorded_at": receipt["executed_at"], "mark": mark}
            legs.append({"receipt": receipt, "replay": copy.deepcopy(receipt), "history": history})
            cash += delta
    state = {"cash": "10000.00", "quantities": dict.fromkeys(("XAU", "XAG", "XPT"), "0.000")}
    return {"portfolio_id": "12", "user_id": "1", "fills": legs,
            "before": state | {"trade_count": 0}, "after": state | {"trade_count": 6}}


class ServingContracts(unittest.TestCase):
    def test_six_unique_reconciled_confirmations_and_normal_history(self):
        stage = load_stage()
        value = sample_fills()
        self.assertEqual(len(stage.validate_fills(value)), 6)
        for change in ("partial", "wrong-original", "wrong-history", "duplicate", "wrong-cash"):
            sample = copy.deepcopy(value)
            if change == "partial":
                sample["fills"].pop()
            elif change == "wrong-original":
                sample["fills"][0]["replay"]["trade_id"] = "12"
            elif change == "wrong-history":
                sample["fills"][0]["history"]["quantity"] = "0.009"
            elif change == "duplicate":
                sample["fills"][5] = sample["fills"][0]
            else:
                sample["after"]["cash"] = "10001.00"
            with self.subTest(change=change), self.assertRaises(ValueError):
                stage.validate_fills(sample)


if __name__ == "__main__":
    unittest.main()
