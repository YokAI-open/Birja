#!/usr/bin/env python3
"""Contracts for the isolated 0031 runtime handoff state machine."""

import hashlib
import importlib.util
import json
import re
import socket
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

MODULE_PATH = Path(__file__).resolve().parents[1] / "bond-runtime-update.py"
SPEC = importlib.util.spec_from_file_location("runtime_update", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def require(value):
    if not value:
        raise ValueError("contract refusal")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True))


class Stage:
    DATASTORES = {"pgdata": ("postgres", "/pg"), "redisdata": ("redis", "/redis")}
    WRITERS = ("backend", "scheduler")
    require = staticmethod(require)
    digest = staticmethod(digest)
    hash_json = staticmethod(hash_json)
    protected = staticmethod(lambda path, **_kwargs: path)
    offset_datetime = staticmethod(datetime.fromisoformat)
    hex_id = staticmethod(
        lambda value, size=64: isinstance(value, str) and re.fullmatch(f"[a-f0-9]{{{size}}}", value)
    )
    read_record = staticmethod(lambda path: json.loads(path.read_text()))
    verify_ops = staticmethod(lambda *_a: None)
    container_ids = staticmethod(lambda _name: [])

    def __init__(self, path):
        self.OPS = path / "ops"
        self.RECOVERY = path / "recovery"
        self.serving_evidence = Mock()
        self.cutover_datastore_ops = Mock(return_value=self.OPS / "original-cutover")


class RuntimeUpdateContracts(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.stage = Stage(Path(workspace.name))
        atomic(MODULE.initial_path(self.stage), {"historical": "unchanged"})
        self.initial_sha = digest(MODULE.initial_path(self.stage))
        self.previous = {
            "source": "a" * 40,
            "runtime": "sha256:" + "1" * 64,
            "mode": "bond-0031-cutover",
            "ops_sha256": "2" * 64,
            "archive_sha256": "3" * 64,
            "backup_config_sha256": "4" * 64,
        }
        self.volumes = {
            key: {
                "name": name,
                "driver": "local",
                "scope": "local",
                "created_at": "2026-12-01T10:00:00Z",
            }
            for key, name in (("pgdata", "postgres"), ("redisdata", "redis"))
        }
        self.request = {
            "format": 1,
            "approved_host": socket.gethostname(),
            "release": "b" * 40,
            "previous_release": self.previous["source"],
            "hosted_run_id": 7,
            "archive_sha256": "5" * 64,
            "receipt_sha256": "6" * 64,
            "previous_archive_sha256": self.previous["archive_sha256"],
            "previous_ops_sha256": self.previous["ops_sha256"],
            "previous_backup_config_sha256": self.previous["backup_config_sha256"],
            "preflight_snapshot_id": "a" * 64,
            "initial_maintenance_sha256": self.initial_sha,
            "volumes": self.volumes,
        }
        self.tree = "e" * 40

    def test_preflight_backup_requires_current_configuration_and_exact_restore(self):
        stage = self.stage
        stage.ENV = {"PATH": "/usr/bin:/bin"}
        recovery = stage.RECOVERY / self.request["previous_archive_sha256"]
        stage.current_release = Mock(return_value=recovery)
        snapshot = self.request["preflight_snapshot_id"]
        stage.command = Mock(return_value=f"recovery_verified=true id={snapshot}\n".encode())
        expected = self.request["previous_backup_config_sha256"]
        backup = Mock()
        backup.config_digest.return_value = expected
        lock = Mock()
        lock.fileno.return_value = 9
        MODULE.verify_preflight_backup(stage, self.request, backup, {}, lock)
        command = stage.command.call_args.args[0]
        self.assertEqual(command[3:], ["recovery-gate", "--snapshot", snapshot,
                                      "--source-release", self.request["previous_release"],
                                      "--source-revision", "0031", "--bundle-sha", recovery.name])
        self.assertEqual(stage.command.call_args.kwargs["env"]["BIRJA_BACKUP_LOCK_FD"], "9")
        self.assertIs(stage.command.call_args.kwargs["lock"], lock)
        backup.config_digest.return_value = "0" * 64
        stage.command.reset_mock()
        with self.assertRaises(ValueError):
            MODULE.verify_preflight_backup(stage, self.request, backup, {}, lock)
        stage.command.assert_not_called()
        backup.config_digest.return_value = expected
        stage.command.return_value = b"recovery_verified=true id=other\n"
        with self.assertRaises(ValueError):
            MODULE.verify_preflight_backup(stage, self.request, backup, {}, lock)

    def proof(self, source, archive):
        return {key: "1" * 64 for key in MODULE.RESTORE_KEYS} | {
            "source": source,
            "archive_sha256": archive,
            "data_epoch": 1,
            "restored_epoch": 1,
        }

    def test_canonical_keeps_fenced_sequence_state_from_the_validated_sql_manifest(self):
        self.stage.decode = json.loads
        backup = Mock()
        backup.schema_guard_sql.return_value = "SELECT 'schema guard';\n"
        backup.manifest_sql.return_value = "SELECT 'manifest with sequence state';"
        driver = MODULE.RuntimeUpdate(
            self.stage, self.request, object(), self.tree, object(), backup, object(), Mock(), Mock()
        )
        manifest = {"revision": "0031", "identity_state": [["users", 101, True], ["trades", 1, False]]}
        driver.compose = Mock(return_value=json.dumps(manifest).encode() + b"\n")

        self.assertEqual(driver.canonical(), manifest)
        driver.compose.assert_called_once()
        self.assertIn("psql", driver.compose.call_args.args)
        self.assertIn(b"REPEATABLE READ READ ONLY", driver.compose.call_args.kwargs["data"])
        self.assertIn(b"SELECT 'manifest with sequence state';", driver.compose.call_args.kwargs["data"])
        backup.validate_manifest.assert_called_once_with(manifest)

    def test_running_datastores_keep_the_original_cutover_mount(self):
        stage = self.stage
        stage.VOLUME_OVERLAY = stage.OPS / "volume-overlay.json"
        binding = {"volumes": self.volumes}
        atomic(stage.VOLUME_OVERLAY, binding)
        module = Mock()
        module.read_bindings.return_value = binding
        module.overlay_value.return_value = binding
        stage.load_module = Mock(return_value=module)
        stage.inspect_service = Mock(side_effect=lambda name: {"Id": f"{name}-id"})
        driver = MODULE.RuntimeUpdate(
            stage, self.request, object(), self.tree, object(), Mock(), object(), Mock(), Mock()
        )
        self.assertEqual(driver.volumes(binding), {"postgres": "postgres-id", "redis": "redis-id"})
        self.assertNotEqual(driver.datastore_ops, driver.prior_ops)
        stage.load_module.assert_called_once_with(
            "runtime_volume_bindings", stage.OPS / "original-cutover/deploy/datastore-bindings.py"
        )
        module.check_running.assert_called_once_with(binding)

    def driver(self):
        stage = self.stage
        backup = Mock(atomic=atomic)
        driver = MODULE.RuntimeUpdate(
            stage, self.request, object(), self.tree, object(), backup, object(), Mock(), Mock()
        )
        for name in (
            "assert_lock",
            "verify_fixed_source",
            "verify_target",
            "probe_roles",
            "checkout",
            "compose",
            "stamp_deploy",
        ):
            setattr(driver, name, Mock())
        driver.volumes = Mock(return_value={"postgres": "pg-id", "redis": "redis-id"})
        driver.freeze = Mock(
            return_value=self.proof(self.previous["source"], self.previous["archive_sha256"])
        )
        driver.recover = Mock(
            return_value=self.proof(self.request["release"], self.request["archive_sha256"])
        )
        driver.activate_recovery = Mock(return_value="9" * 64)
        stage.serving_evidence.return_value = {
            "runtime_ready": True,
            "dividends": {},
            "admission": None,
            "volumes": self.volumes,
        }
        record = {
            "request_sha256": stage.hash_json(self.request),
            "tree": self.tree,
            "ops_sha256": "8" * 64,
            "runtime": "sha256:" + "7" * 64,
            "binding": {},
            "datastores": driver.volumes.return_value,
            "admission": None,
            "dividends": {},
            "predecessor": self.previous,
            "writers_may_have_started": False,
        }
        return driver, record

    def test_only_exact_host_source_and_distinct_archive_are_admitted(self):
        stage = self.stage
        self.assertEqual(
            MODULE.validate_request(stage, self.request, self.request["release"]), self.request
        )
        for altered in (
            {"approved_host": "another-host"},
            {"previous_release": self.request["release"]},
            {"archive_sha256": self.prior_archive},
            {"hosted_run_id": True},
            {"other": None},
            {"volumes": dict.fromkeys(self.volumes, self.volumes["pgdata"])},
        ):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                MODULE.validate_request(stage, self.request | altered, self.request["release"])

    @property
    def prior_archive(self):
        return self.previous["archive_sha256"]

    def test_success_commits_proof_only_after_verified_post_update_restore(self):
        driver, record = self.driver()

        def before_restore(*_args):
            self.assertIsNone(MODULE.active_receipt(self.stage))
            persisted = self.stage.read_record(driver.progress)
            self.assertTrue(persisted["writers_may_have_started"])
            return self.proof(self.request["release"], self.request["archive_sha256"])

        driver.recover.side_effect = before_restore
        completed = driver.continue_update(record)
        self.assertEqual(MODULE.active_receipt(self.stage), completed)
        self.assertEqual(self.initial_sha, digest(MODULE.initial_path(self.stage)))
        driver.compose.assert_called_once()
        self.assertEqual(
            driver.compose.call_args.args[2:],
            ("up", "-d", "--wait", "--no-build", "--no-deps", "backend", "scheduler"),
        )

    def test_fence_failure_reopens_only_previous_writers_on_same_volumes(self):
        driver, record = self.driver()

        def failed_fence(value):
            value["fence_intent"] = 1
            raise ValueError("backup refused")

        driver.freeze.side_effect = failed_fence
        with self.assertRaisesRegex(ValueError, "backup refused"):
            driver.continue_update(record)
        driver.checkout.assert_not_called()
        driver.activate_ops.assert_not_called()
        driver.compose.assert_called_once()
        self.assertEqual(
            driver.compose.call_args.args,
            (
                driver.prior_ops,
                driver.prior_images,
                "up",
                "-d",
                "--wait",
                "--no-build",
                "--no-deps",
                "backend",
                "scheduler",
            ),
        )
        self.assertIsNone(MODULE.active_receipt(self.stage))

    def test_failure_after_writer_marker_resumes_without_reopening_previous_writers(self):
        driver, record = self.driver()
        driver.checkout.side_effect = ValueError("interrupted")
        with self.assertRaisesRegex(ValueError, "interrupted"):
            driver.continue_update(record)
        self.assertTrue(self.stage.read_record(driver.progress)["writers_may_have_started"])
        driver.compose.assert_not_called()
        self.assertIsNone(MODULE.active_receipt(self.stage))
        driver.checkout.side_effect = None
        self.assertEqual(
            driver.continue_update(self.stage.read_record(driver.progress))["source"],
            self.request["release"],
        )
        driver.freeze.assert_called_once()
        driver.compose.assert_called_once()
        self.assertEqual(driver.compose.call_args.args[1], driver.images)

    def test_changed_datastore_identity_refuses_before_write(self):
        driver, record = self.driver()
        driver.volumes.return_value = {"postgres": "different-instance", "redis": "redis-id"}
        with self.assertRaises(ValueError):
            driver.continue_update(record)
        driver.freeze.assert_not_called()
        driver.compose.assert_not_called()
        self.assertIsNone(MODULE.active_receipt(self.stage))

    def test_changed_effective_configuration_refuses_before_fencing(self):
        driver, record = self.driver()
        driver.verify_target = MODULE.RuntimeUpdate.verify_target.__get__(driver)
        self.stage.ROLES = {"backend": "app", "scheduler": "scheduler", "migrate": "migrator"}
        current = {
            "services": {
                name: {"image": record["runtime"], "environment": {"STOCK_DATA_ENABLED": "false"}}
                for name in self.stage.ROLES
            }
        }
        original = {
            "services": {
                name: {"image": record["runtime"], "environment": {"STOCK_DATA_ENABLED": "true"}}
                for name in self.stage.ROLES
            }
        }
        candidate = self.stage.OPS / "releases" / record["ops_sha256"]
        record["compose_sha256"] = hash_json(driver.renderer(original, candidate))
        driver.target_config = Mock(return_value=current)
        with self.assertRaises(ValueError):
            driver.continue_update(record)
        driver.freeze.assert_not_called()
        driver.compose.assert_not_called()

    def test_active_receipt_refuses_changed_initial_proof_or_missing_clone_receipt(self):
        driver, record = self.driver()
        completed = driver.continue_update(record)
        path = MODULE.upkeep(self.stage) / "current.json"
        atomic(path, completed | {"successor_restore": completed["predecessor_restore"]})
        with self.assertRaises(ValueError):
            MODULE.active_receipt(self.stage)
        atomic(path, completed)
        atomic(MODULE.initial_path(self.stage), {"historical": "changed"})
        with self.assertRaises(ValueError):
            MODULE.active_receipt(self.stage)


if __name__ == "__main__":
    unittest.main()
