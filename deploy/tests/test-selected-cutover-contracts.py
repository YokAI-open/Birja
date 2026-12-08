#!/usr/bin/env python3
"""Offline dispatch/refusal/preservation/cleanup; never integration evidence."""
import ast
import copy
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('selected', HERE / 'selected-cutover.py')
selected = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selected)


def bond_stage():
    spec = importlib.util.spec_from_file_location(
        "bond_stage", HERE.parent / "bond-release-stage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BondPreflightContracts(unittest.TestCase):
    def request(self):
        return {
            "format": 1,
            "approved_host": "birja-host",
            "release": "b" * 40,
            "hosted_run_id": 123,
            "archive_sha256": "a" * 64,
            "receipt_sha256": "b" * 64,
            "previous_archive_sha256": "c" * 64,
            "previous_ops_sha256": "d" * 64,
            "packet_sha256": {
                name: "e" * 64
                for name in (
                    "treasury-quote.json", "treasury-contract.json",
                    "corporate-quote.json", "corporate-contract.json",
                )
            },
            "volumes": {
                service: {
                    kind: {"name": service + "-" + kind, "driver": "local",
                           "scope": "local", "created_at": "2026-12-07T10:00:00Z"}
                    for kind in ("original", "candidate")
                }
                for service in ("pgdata", "redisdata")
            },
        }

    def test_exact_live_request_is_host_bound_and_disallows_execution_overrides(self):
        stage = bond_stage()
        request = self.request()
        self.assertEqual(stage.validate_request(request, "b" * 40, "birja-host"), request)
        alterations = (
            {"approved_host": "different-host"},
            {"release": "a" * 40},
            {"fixture_id": "unrelated-fixture"},
            {"clock": "2026-12-07T10:00:00Z"},
            {"archive_sha256": request["previous_archive_sha256"]},
            {"volumes": dict.fromkeys(("pgdata", "redisdata"), request["volumes"]["pgdata"])},
            {"packet_sha256": {"treasury-quote.json": "a" * 64}},
        )
        for change in alterations:
            with self.subTest(fields=tuple(change)), self.assertRaises(ValueError):
                stage.validate_request(request | change, "b" * 40, "birja-host")


class BondSupervisorContracts(unittest.TestCase):
    def run_stage(self, fail=None, record=None):
        stage = bond_stage()
        events = []
        record = record if record is not None else {"writes_may_have_started": False, "steps": {}}

        class Driver:
            def assert_lock(self):
                events.append("lock")

            def save(self, value):
                events.append("possible-writer" if value["writes_may_have_started"] else "saved")

            def __getattr__(self, step):
                def task(_record):
                    events.append(step)
                    if step == fail:
                        raise ValueError("synthetic refusal")
                    return {"step": step}
                return task

        try:
            stage.supervise(Driver(), record)
        except ValueError:
            self.assertIsNotNone(fail)
        return events, record

    def test_initial_cutover_orders_authority_and_copy_before_any_writer(self):
        steps, record = self.run_stage()
        cursor = -1
        for expected in ("prepare", "fence", "verify_original", "copy_original", "migrate",
                         "admit", "confirm_admission", "possible-writer", "start_writers",
                         "verify_serving", "select_recovery"):
            cursor = steps.index(expected, cursor + 1)
        self.assertTrue(record["writes_may_have_started"])

    def test_refusal_before_first_writer_and_resume_after_first_possible_writer(self):
        events, record = self.run_stage(fail="confirm_admission")
        self.assertNotIn("start_writers", events)
        self.assertFalse(record["writes_may_have_started"])
        self.assertIn("recover_original", events)

        events, record = self.run_stage(fail="select_recovery")
        self.assertNotIn("recover_original", events)
        events, record = self.run_stage(record=record)
        self.assertTrue(record["writes_may_have_started"])
        self.assertIn("resume", events)
        self.assertIn("select_recovery", events)
        self.assertTrue({"fence", "verify_original", "copy_original", "migrate", "admit",
                         "confirm_admission"}.isdisjoint(events))

    def test_selected_copy_mounts_existing_originals_readonly_and_compares_bytes(self):
        stage = bond_stage()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            volumes = {}
            for name in ("pgdata", "redisdata"):
                original, candidate = root / name, root / (name + "-candidate")
                original.mkdir()
                candidate.mkdir()
                (original / "state").write_text(name)
                volumes[name] = (original, candidate)

            def transfer(args, *, timeout):
                self.assertIn("--network", args)
                origin = next(value for value in args if str(value).endswith("target=/original,readonly"))
                found = next(value for value in args if str(value).endswith("target=/candidate"))
                source = origin.removeprefix("type=bind,source=").split(",", 1)[0]
                dest = found.removeprefix("type=bind,source=").split(",", 1)[0]
                self.assertIn((Path(source), Path(dest)), volumes.values())
                shutil.copytree(source, dest, dirs_exist_ok=True)

            with mock.patch.object(stage, "command", side_effect=transfer) as copy_data:
                evidence = stage.cold_copy_pair(volumes, "sha256:" + "a" * 64)
                self.assertEqual(copy_data.call_count, 2)
                self.assertEqual(evidence["pgdata"]["files"], 1)
                with self.assertRaises(ValueError):
                    stage.cold_copy_pair(volumes, "sha256:" + "a" * 64)
                self.assertEqual(copy_data.call_count, 2)


class BondHostContracts(unittest.TestCase):
    def admission_reports(self, stage):
        now = stage.datetime.now(stage.timezone.utc)
        opening = now - timedelta(seconds=5)
        preopen = {"revision": "0031", "status": "ready", "checked_at": (opening - timedelta(seconds=1)).isoformat(),
                   "issues": [
            {"category": category, "issue_key": issue, "status": "ready", "reason": "market_closed",
             "input_digest": "a" * 64, "contract_digest": "b" * 64, "observed_on": now.date().isoformat(),
             "version_id": 1, "contract_review_id": 1, "expires_at": (now + timedelta(hours=4)).isoformat(),
             "next_open_at": opening.isoformat()}
            for category, issue in stage.COHORTS.items()]}
        opened = copy.deepcopy(preopen)
        opened["checked_at"] = (opening + timedelta(seconds=1)).isoformat()
        for issue in opened["issues"]:
            issue.update(reason="open", next_open_at=None)
        return preopen, opened

    def test_writer_boundary_compares_independently_eligible_packet_and_app_across_open(self):
        stage = bond_stage()
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.runtime, driver.ops, driver.new_images, driver.packets = "fixture-runtime", None, None, {}
        driver.writers_stopped = mock.Mock()
        driver.candidate_readback = mock.Mock()
        closed, app = self.admission_reports(stage)
        packet = stage.admission_evidence(closed)
        driver.dc = mock.Mock(return_value=stage.encode(app))
        record = {"steps": {"admit": {"packet_admission": packet}}}
        with mock.patch.object(stage, "check_packets", return_value=packet):
            proof = driver.confirm_admission(record)
            self.assertEqual(proof["packet"], packet)
            self.assertEqual(proof["app"], stage.admission_evidence(app))
            self.assertNotEqual(proof["packet"]["checked_at"], proof["app"]["checked_at"])
            app["issues"][0]["input_digest"] = "c" * 64
            driver.dc.return_value = stage.encode(app)
            with self.assertRaises(ValueError):
                driver.confirm_admission(record)

    def test_maintenance_receipt_keeps_closed_boundary_and_open_serving_proof(self):
        stage = bond_stage()
        closed, opened = (stage.admission_evidence(report) for report in self.admission_reports(stage))
        volumes = BondPreflightContracts().request()["volumes"]
        record = {"scope": "production-bond-0031", "source": "a" * 40, "archive_sha256": "b" * 64,
                  "writer_admission": {"packet": closed, "app": closed}, "serving_admission": opened,
                  "steps": {"prepare": {"runtime": "fixture"}, "fence": {},
                            "verify_original": dict.fromkeys(("snapshot_id", "manifest_sha256",
                                                               "dump_sha256", "canonical_sha256"), "c" * 64),
                            "copy_original": {"canonical_verified": True,
                                              "contents": dict.fromkeys(volumes), "volumes": volumes},
                            "migrate": {"revision": "0031", "runtime_image": "fixture"},
                            "admit": {"packet_admission": closed},
                            "start_writers": {"revision": "0031", "writer_image": "fixture"},
                            "verify_serving": {"runtime": "fixture", "runtime_ready": True, "trading_ready": True},
                            "select_recovery": {}}}
        status = {"runtime": "fixture", "runtime_ready": True, "trading_ready": True, "trading_reason": "admitted",
                  "volumes": {name: pair["candidate"] for name, pair in volumes.items()}}
        file = stage.OPS / "bond-cutover/maintenance.json"
        with mock.patch.multiple(stage, read_record=lambda _: record, digest=lambda _: "fixture-sha",
                                 with_active_stage=lambda verify: verify(record, status)):
            output = io.StringIO()
            with redirect_stdout(output):
                stage.verify_maintenance(file)
            proof = stage.decode(output.getvalue())
            self.assertTrue(proof["ready"])
            self.assertTrue(proof["rollout_admission_verified"])
            successor = {"scope": "production-bond-runtime-0031", "source": "f" * 40,
                         "initial_maintenance_sha256": "fixture-sha"}
            live_status = {**status, "runtime": "updated-runtime"}
            output = io.StringIO()
            with mock.patch.object(stage, "with_active_stage",
                                   side_effect=lambda verify: verify(successor, live_status)), redirect_stdout(output):
                stage.verify_maintenance(file)
            historical = stage.decode(output.getvalue())
            self.assertTrue(historical["rollout_admission_verified"])
            self.assertEqual(historical["release"], record["source"])
            self.assertEqual(historical["serving_release"], successor["source"])
            for issue in record["serving_admission"]["issues"].values():
                issue["input_digest"] = "d" * 64
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaises(SystemExit):
                stage.verify_maintenance(file)
            proof = stage.decode(output.getvalue())
            self.assertTrue(proof["runtime_ready"])
            self.assertFalse(proof["rollout_admission_verified"])

    def test_serving_runtime_is_ready_even_when_protected_trading_evidence_is_held(self):
        stage = bond_stage()
        release = "a" * 40
        runtime = "sha256:" + "b" * 64
        ops = Path("/fixture/ops/selected")
        binding = {"volumes": BondPreflightContracts().request()["volumes"]}
        module = mock.Mock()
        module.read_bindings.return_value = binding
        services = {name: {"command": [name], "environment": {}} for name in stage.WRITERS}
        preopen, app = self.admission_reports(stage)
        expected = stage.admission_evidence(preopen)
        serving = stage.admission_evidence(app)
        scheduler = {"revision": "0031", "status": "ready", "mode": "serving", "reason": "cycle_completed",
                     "cycle_completed_at": "2026-12-07T16:00:00+00:00", "checked_at": "2026-12-07T16:01:00+00:00"}
        dividend = {"revision": "0031", "status": "disabled"}

        def inspection(name):
            return {"Id": name, "Image": runtime, "State": {"Health": {"Status": "healthy"}},
                    "Config": {"Cmd": [name], "Env": []},
                    "NetworkSettings": {"Networks": ["birja-prod_app", "birja-prod_data"]}}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deploys.log").write_text(f"fixture {release} frontend bond-0031-cutover\n")
            with mock.patch.multiple(stage, STATE=root, verify_ops=mock.Mock(),
                    current_release=lambda _: ops, protected=lambda path: path,
                    load_module=lambda *_: module, render=lambda *_, **_options: ([], {}, {"services": services}),
                    verify_effective=mock.Mock(), inspect_service=inspection, role_binding=mock.Mock(),
                    command=mock.DEFAULT) as stubs:
                production = stage.ProductionCutover.__new__(stage.ProductionCutover)
                production.ops, production.source, production.runtime, production.lock = ops, release, runtime, None
                production.candidate_readback = mock.Mock()
                record = {"writer_admission": {"packet": expected, "app": expected},
                          "steps": {"prepare": {"original_dividend": {"revision": "0029", "status": "disabled"}}}}
                for change, reason in (
                    ({}, "admitted"),
                    ({"contract_digest": "c" * 64}, "admission_differs_from_writer_boundary"),
                    ({"reason": "market_closed", "next_open_at": app["issues"][0]["expires_at"]},
                     "admission_expired_or_invalid"),
                    ({"expires_at": "2000-01-03T18:00:00+00:00"}, "admission_expired_or_invalid"),
                    ({"status": "refused"}, "admission_refused"),
                ):
                    with self.subTest(change=change):
                        current = copy.deepcopy(app)
                        if change == {"status": "refused"}:
                            current = {"status": "refused", "reason": "admission_refused"}
                        else:
                            current["issues"][0].update(change)
                        stubs["command"].side_effect = [
                            release.encode(), stage.encode(current), stage.encode(scheduler), stage.encode(dividend)]
                        report = production.verify_serving(record)
                        self.assertTrue(report["runtime_ready"])
                        self.assertIs(report["trading_ready"], not change)
                        self.assertEqual(report["trading_reason"], reason)
                        self.assertEqual(record["serving_admission"], serving)
                        self.assertEqual(record["writer_admission"]["app"], expected)

    def test_selected_recovery_is_activated_when_current_bond_admission_is_held(self):
        stage = bond_stage()
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.source = "a" * 40
        driver.ops = Path("/fixture/ops/selected")
        driver.original_ops = Path("/fixture/ops/original")
        driver.original_recovery = Path("/fixture/recovery/original")
        driver.archive = Path("/fixture/archive")
        driver.lock = mock.Mock()
        driver.backup = mock.Mock()
        driver.candidate_readback = mock.Mock()
        driver.restore = mock.Mock()
        release = Path("/fixture/recovery/selected")
        driver.restore.activate_staged.return_value = release
        driver.request = BondPreflightContracts().request()
        config = {"release": stage.ORIGINAL_SOURCE,
                  "recovery_files": [str(driver.original_ops / "MANIFEST.json")]}
        backup = mock.Mock()
        backup.recovery_binding.return_value = {"bundle_sha256": release.name}
        record = {"steps": {"verify_serving": {"runtime_ready": True, "trading_ready": False}}}
        with mock.patch.multiple(stage, read_record=lambda _: config, verify_recovery=mock.Mock(),
                load_module=lambda *_: backup, current_release=lambda base: (
                    driver.ops if base == stage.OPS else release)):
            self.assertEqual(driver.select_recovery(record)["archive_sha256"], release.name)
        self.assertTrue(driver.restore.activate_staged.call_args.kwargs["transition"]["serving_ready"])
        self.assertEqual(config["release"], driver.source)

    def test_expired_admission_refuses_boundary_but_can_restart_already_selected_writers(self):
        stage = bond_stage()
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.ops = Path("/fixture/ops/selected")
        driver.runtime = "sha256:" + "a" * 64
        driver.new_images = Path("/fixture/selected-images.json")
        driver.source = "b" * 40
        driver.packets = {}
        driver.writers_stopped = mock.Mock()
        driver.candidate_readback = mock.Mock()
        driver.dc = mock.Mock(side_effect=[b"", b""])
        driver.activate_ops = mock.Mock()
        driver.checkout_selected_source = mock.Mock()
        driver.shell_control = mock.Mock()
        driver.revision = mock.Mock(return_value="0031")
        expiry = "2000-01-03T18:00:00+00:00"
        app = {"checked_at": "2000-01-03T17:00:00+00:00", "issues": {
            category: {"issue_key": issue, "input_digest": "a" * 64,
                       "contract_digest": "b" * 64, "expires_at": expiry}
            for category, issue in stage.COHORTS.items()}}
        driver.app_admission = mock.Mock(return_value=app)
        record = {"writes_may_have_started": False, "steps": {"admit": {"packet_admission": app},
            "prepare": {"frontend": "/fixture/frontend", "frontend_sha256": stage.hash_json({})}}}
        with mock.patch.object(stage, "check_packets", return_value=app), self.assertRaises(ValueError):
            driver.confirm_admission(record)
        record.update(writes_may_have_started=True, writer_admission={"packet": app, "app": app})
        with mock.patch.multiple(stage, protected=lambda path, **_mode: path,
                                 filesystem_evidence=lambda _path: {}):
            self.assertEqual(driver.start_writers(record)["revision"], "0031")
        driver.checkout_selected_source.assert_called_once_with(record)
        driver.activate_ops.assert_called_once_with(driver.ops)
        self.assertEqual(driver.dc.call_args.args,
            (driver.ops, "up", "-d", "--wait", "--no-build", "--no-deps", *stage.WRITERS))

    def test_ops_switch_preserves_previous_release_after_interruption(self):
        shell = (HERE.parent / "deploy-entrypoint.sh").read_text()
        python = shell.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
        tree = ast.parse(python)
        activate = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == "activate_ops")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original, release = (root / "releases" / name for name in ("original", "selected"))
            original.mkdir(parents=True)
            release.mkdir()
            pointer = root / "current"
            pointer.symlink_to(original)
            (root / "current.tmp").symlink_to(original)
            orphan = root / ".activate-orphan"
            orphan.mkdir()
            (orphan / "current").symlink_to(original)
            verify = mock.Mock()
            os_module = mock.Mock(wraps=sys.modules["os"])
            os_module.O_DIRECTORY = sys.modules["os"].O_DIRECTORY
            namespace = {"verify": verify, "tempfile": tempfile, "Path": Path, "os": os_module}
            code = compile(ast.Module(body=[activate], type_ignores=[]), "deploy-entrypoint.sh", "exec")
            exec(code, namespace)  # noqa: S102 - Execute the repository's activation function in the fixture.
            os_module.replace.side_effect = OSError("interrupted before pointer replacement")
            with self.assertRaises(OSError):
                namespace["activate_ops"](release)
            self.assertEqual(pointer.readlink(), original)
            os_module.replace.side_effect = None
            namespace["activate_ops"](release)
            namespace["activate_ops"](release)
            self.assertEqual(pointer.readlink(), release)
            self.assertEqual((orphan / "current").readlink(), original)
            self.assertTrue(original.is_dir())

    def test_selected_source_retries_interruption_on_either_git_head(self):
        stage = bond_stage()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            origin = root / "exact"
            origin.mkdir()

            def git(repo, *args):
                result = stage.command(["/usr/bin/git", "-C", repo, *args])
                return result.decode().strip()

            git(origin, "init", "-b", "main")
            git(origin, "config", "user.name", "Fixture")
            git(origin, "config", "user.email", "fixture@example.invalid")
            (origin / "deploy").mkdir()
            for name in ("old", "new"):
                (origin / "tracked").write_text(name + "\n")
                (origin / "deploy/deploy.sh").write_text(name + " tracked fixture\n")
                git(origin, "add", "--", "tracked", "deploy/deploy.sh")
                git(origin, "commit", "-m", name)
            old = git(origin, "rev-parse", "HEAD^")
            new = git(origin, "rev-parse", "HEAD")
            tree = git(origin, "rev-parse", "HEAD^{tree}")
            for after_checkout in (False, True):
                with self.subTest(after_checkout=after_checkout):
                    app = root / str(after_checkout)
                    git(origin, "clone", "--no-hardlinks", str(origin), str(app))
                    git(app, "checkout", "--detach", old)
                    git(app, "sparse-checkout", "set", "--no-cone", "/*", "!/deploy/")
                    with (app / ".git/info/exclude").open("a") as stream:
                        stream.write("\n/deploy/\n")
                    launcher = app / "deploy/deploy.sh"
                    launcher.parent.mkdir(exist_ok=True)
                    launcher.write_bytes(stage.LEGACY_LAUNCHER)
                    launcher.chmod(0o500)
                    stale = launcher.with_suffix(".sh.handoff")
                    stale.write_bytes(b"fixture temporary file\n")
                    orphan = launcher.parent / ".source-handoff-orphan"
                    orphan.mkdir()
                    (orphan / "deploy.sh").write_bytes(b"fixture orphan\n")
                    driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
                    driver.assert_lock = mock.Mock()
                    driver.lock, driver.source, driver.tree = None, new, tree
                    driver.ops = root / "ops-sealed"
                    driver.receipt = root / f"journal-{after_checkout}.json"
                    driver.backup = SimpleNamespace(atomic=lambda path, value: path.write_bytes(stage.encode(value)))
                    record = {"source": new, "tree": tree, "writes_may_have_started": True,
                              "steps": {"prepare": {"ops_sha256": driver.ops.name}}}

                    def fixture_protected(path, *, directory=False, **_mode):
                        self.assertEqual(path.resolve(strict=True), path)
                        self.assertEqual(path.is_dir(), directory)
                        return path

                    actual_command = stage.command

                    def interrupt(args, **kwargs):
                        if args[3:5] == ["checkout", "--detach"]:
                            self.assertFalse(launcher.exists())
                            self.assertFalse(stage.decode(driver.receipt.read_bytes())["source_handoff"]["completed"])
                            if after_checkout:
                                actual_command(args, **kwargs)
                            os._exit(75)
                        return actual_command(args, **kwargs)

                    with mock.patch.multiple(stage, APP=app, ROOT=origin, ORIGINAL_SOURCE=old,
                                             protected=fixture_protected):
                        if not after_checkout:
                            launcher.unlink()
                            with self.assertRaises(ValueError):
                                driver.checkout_selected_source(record)
                            launcher.write_bytes(stage.LEGACY_LAUNCHER)
                            launcher.chmod(0o500)
                        child = os.fork()
                        if child == 0:
                            try:
                                with mock.patch.object(stage, "command", side_effect=interrupt):
                                    driver.checkout_selected_source(record)
                            finally:
                                os._exit(1)
                        _, status = os.waitpid(child, 0)
                        self.assertEqual(os.waitstatus_to_exitcode(status), 75)
                        self.assertFalse(launcher.exists())
                        self.assertEqual(git(app, "rev-parse", "HEAD"), new if after_checkout else old)
                        saved = stage.decode(driver.receipt.read_bytes())
                        self.assertFalse(saved["source_handoff"]["completed"])
                        if not after_checkout:
                            def unavailable_checkout(args, **kwargs):
                                if args[3:5] == ["checkout", "--detach"]:
                                    raise OSError("fixture checkout unavailable")
                                return actual_command(args, **kwargs)

                            with mock.patch.object(stage, "command", side_effect=unavailable_checkout):
                                with self.assertRaises(OSError):
                                    driver.checkout_selected_source(saved)
                            self.assertEqual(git(app, "rev-parse", "HEAD"), old)
                            self.assertEqual(launcher.read_bytes(), stage.LEGACY_LAUNCHER)
                            self.assertFalse(saved["source_handoff"]["completed"])
                        driver.checkout_selected_source(saved)
                        self.assertEqual(git(app, "rev-parse", "HEAD"), new)
                        self.assertEqual(launcher.read_bytes(), stage.LEGACY_LAUNCHER)
                        self.assertEqual(launcher.stat().st_mode & 0o777, 0o500)
                        inode = launcher.stat().st_ino
                        driver.checkout_selected_source(saved)
                        self.assertEqual(launcher.stat().st_ino, inode)
                        self.assertTrue(stage.decode(driver.receipt.read_bytes())["source_handoff"]["completed"])
                        self.assertTrue(stale.exists())
                        self.assertTrue(orphan.exists())
                        (app / "tracked").write_text("unapproved fixture edit\n")
                        with self.assertRaises(ValueError):
                            driver.checkout_selected_source(saved)
                        self.assertEqual(launcher.read_bytes(), stage.LEGACY_LAUNCHER)

    def test_original_manifest_read_uses_refreshed_inventory_and_verified_bytes(self):
        stage = bond_stage()
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.original_recovery = Path("/fixture/recovery/original")
        driver.original_ops = Path("/fixture/ops/original")
        driver.writers_stopped = mock.Mock()
        driver.assert_lock = mock.Mock()
        canonical = {"revision": "0029", "ledger": "fixture"}
        raw = stage.encode(canonical | {"release": stage.ORIGINAL_SOURCE})
        snapshot = "b" * 64
        receipt = {"snapshot_id": snapshot, "manifest_sha256": stage.hashlib.sha256(raw).hexdigest()}
        driver.canonical_original = mock.Mock(return_value=canonical)
        retained = mock.Mock()
        driver.backup = retained
        retained.config_digest.return_value = "fixture-config"
        retained.strict_json.side_effect = stage.decode
        retained.Job.return_value.restic.return_value = raw
        record = {"steps": {"fence": {"stopped_epoch": 1700000000},
                            "prepare": {"original_config_sha256": "fixture-config"}}}

        def verify_snapshot(*args):
            self.assertEqual(args, (driver.original_recovery, stage.ORIGINAL_SOURCE, "0029", 1700000000))
            retained.load_config.return_value = {"quota": "newly refreshed fixture"}
            return receipt

        driver.recover_snapshot = mock.Mock(side_effect=verify_snapshot)
        self.assertEqual(driver.verify_original(record)["canonical_sha256"], stage.hash_json(canonical))
        retained.Job.assert_called_once_with({"quota": "newly refreshed fixture"})
        retained.Job.return_value.restic.assert_called_once_with("dump", snapshot, "/manifest.json")
        retained.strict_json.reset_mock()
        retained.Job.return_value.restic.return_value = raw + b"\n"
        with self.assertRaises(ValueError):
            driver.verify_original(record)
        retained.strict_json.assert_not_called()

    def test_prefence_identity_allows_original_recovery_after_partial_stop_or_failed_backup(self):
        for failure in ("stop", "backup"):
            with self.subTest(failure=failure):
                self.check_original_recovery(failure)

    def check_original_recovery(self, failure):
        stage = bond_stage()
        request = BondPreflightContracts().request()
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.request = request
        driver.binding = {"volumes": request["volumes"]}
        old = copy.deepcopy(driver.binding)
        for pair in old["volumes"].values():
            pair["candidate"] = pair["original"]
        driver.original_ops = Path("/fixture/ops/original")
        driver.original_recovery = Path("/fixture/recovery/original")
        driver.old_images = Path("/fixture/images.json")
        driver.runtime = "unused-fixture-runtime"
        driver.packets = {}
        driver.assert_lock = mock.Mock()
        driver.save = mock.Mock()
        posture = {"backend": {"PRICE_SOURCE": "kraken"}, "scheduler": {}}
        images = {"backend": "sha256:" + "a" * 64, "scheduler": "sha256:" + "b" * 64}
        binding_module = mock.Mock()
        binding_module.read_bindings.return_value = old
        binding_module.overlay_value.return_value = {"volumes": stage.binding_overlay(old)}
        driver.backup = mock.Mock()
        driver.backup.config_digest.return_value = "fixture-config"
        driver.canonical_original = mock.Mock(return_value={"revision": "0029"})
        driver.recover_snapshot = mock.Mock(side_effect=OSError("backup does not complete"))
        driver.prepare = mock.Mock(return_value={"original_binding": old, "packet_admission": {},
            "posture_sha256": stage.hash_json(posture), "original_config_sha256": "fixture-config"})
        driver.mounted_datastores = mock.Mock(return_value={
            name: (pair["candidate"]["name"], "fixture-" + name, True)
            for name, pair in old["volumes"].items()})
        record = {"steps": {}, "writes_may_have_started": False}
        running = dict.fromkeys(stage.WRITERS, True)
        journal = {}
        driver.save.side_effect = lambda value: journal.update(copy.deepcopy(value))

        def dc(ops, action, *options, **kwargs):
            self.assertEqual(ops, driver.original_ops)
            self.assertEqual(journal["fence_intent"]["writer_images"], images)
            if action == "stop":
                running["backend"] = False
                if failure == "stop":
                    raise OSError("stop interrupted between writers")
                running["scheduler"] = False
            else:
                self.assertIn("--no-deps", options)
                self.assertEqual(kwargs["images"], driver.old_images)
                self.assertTrue(journal["original_writers_reopen_pending"])
                running.update(dict.fromkeys(running, True))

        def inspect(service, *, running: bool | None = True):
            state = writer_running[service]
            self.assertTrue(running is None or state is running)
            return {"Image": images[service]}

        writer_running = running
        driver.dc = mock.Mock(side_effect=dc)
        with mock.patch.multiple(stage,
                check_packets=lambda *_: {}, same_inputs=lambda *_: True,
                original_serving=mock.Mock(return_value=(old, {}, posture, images, {})),
                current_release=lambda base: driver.original_ops if base == stage.OPS else driver.original_recovery,
                verify_ops=mock.Mock(), verify_recovery=mock.Mock(), load_module=lambda *_: binding_module,
                container_ids=lambda name: [name], inspect_service=inspect,
                read_record=lambda path: {"services": {name: {"image": image, "pull_policy": "never"}
                    for name, image in images.items()}} if path == driver.old_images
                    else binding_module.overlay_value(old)):
            with self.assertRaises(OSError):
                stage.supervise(driver, record)
            self.assertTrue(journal["original_reopened"])
            self.assertTrue(all(running.values()))
            self.assertNotIn("verify_original", record["steps"])
            self.assertFalse(record["writes_may_have_started"])
            with self.assertRaises(ValueError):
                stage.supervise(driver, copy.deepcopy(journal))
            self.assertTrue(all(running.values()))
            self.assertEqual(driver.prepare.call_count, 1)

    def test_partial_binding_selection_replays_to_renderable_compose_overlay(self):
        stage = bond_stage()
        request = BondPreflightContracts().request()
        new = {"format": 1, "project": "birja-prod", "volumes": request["volumes"]}
        old = copy.deepcopy(new)
        for pair in old["volumes"].values():
            pair["candidate"] = pair["original"]
        record = {"steps": {"prepare": {"original_binding": old}}}
        driver = stage.ProductionCutover.__new__(stage.ProductionCutover)
        driver.original_ops = HERE.parent.parent
        driver.request = request
        driver.binding = new
        driver.assert_lock = mock.Mock()
        driver.mounted_datastores = mock.Mock(return_value={})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binding, overlay, journal = (root / name for name in ("binding.json", "volumes.json", "journal.json"))
            binding.write_bytes(stage.encode(old))
            overlay.write_bytes(stage.encode({"volumes": stage.binding_overlay(old)}))

            def put(path, value):
                if path == overlay:
                    self.assertEqual(stage.decode(journal.read_bytes())["routing"]["binding"], new)
                    raise OSError("interrupted between routing files")
                path.write_bytes(stage.encode(value))

            driver.backup = SimpleNamespace(atomic=put)
            driver.save = lambda saved: journal.write_bytes(stage.encode(saved))
            with mock.patch.multiple(stage, BINDINGS=binding, VOLUME_OVERLAY=overlay,
                                     protected=lambda path, **_mode: path,
                                     read_record=lambda path: stage.decode(path.read_bytes())):
                with self.assertRaises(OSError):
                    driver.select_binding(record, new)
                self.assertEqual(stage.decode(binding.read_bytes()), new)
                self.assertEqual(stage.decode(overlay.read_bytes())["volumes"], stage.binding_overlay(old))
                driver.backup.atomic = lambda path, value: path.write_bytes(stage.encode(value))
                driver.select_binding(stage.decode(journal.read_bytes()), new)
                self.assertEqual(stage.decode(overlay.read_bytes())["volumes"], stage.binding_overlay(new))

            if shutil.which("docker") is not None:
                base = root / "compose.json"
                base.write_bytes(stage.encode({
                    "services": {"postgres": {"image": "fixture",
                                              "volumes": ["pgdata:/var/lib/postgresql"]},
                                 "redis": {"image": "fixture", "volumes": ["redisdata:/data"]}},
                    "volumes": {"pgdata": {}, "redisdata": {}},
                }))
                rendered = subprocess.run(
                    [stage.DOCKER, "compose", "--project-name", "birja-bond-review-fixture",
                     "-f", base, "-f", overlay, "config", "--format", "json"],
                    check=True, capture_output=True,
                )
                self.assertEqual(stage.decode(rendered.stdout)["volumes"], stage.binding_overlay(new))

            self.check_reverse_route(stage, driver, record, binding, overlay, old)

    def check_reverse_route(self, stage, driver, record, binding, overlay, old):
        # Candidate PostgreSQL started and Redis is still stopped on the original route.
        original_recovery = Path("/fixture/recovery/original")
        driver.original_recovery = original_recovery
        driver.old_images = binding.with_name("old-images.json")
        driver.lock = None
        driver.writers_stopped = mock.Mock()
        driver.dc = mock.Mock()
        driver.backup.config_digest = lambda _: "fixture-config"
        driver.backup.load_config = lambda _: {}
        canonical = {"revision": "0029"}
        driver.canonical_original = mock.Mock(return_value=canonical)
        writer_images = {"backend": "sha256:" + "a" * 64, "scheduler": "sha256:" + "b" * 64}
        driver.old_images.write_bytes(stage.encode({"services": {
            name: {"image": image, "pull_policy": "never"} for name, image in writer_images.items()}}))
        record["writes_may_have_started"] = False
        record["fence_intent"] = {"ops": driver.original_ops.name,
                                  "recovery": original_recovery.name, "writer_images": writer_images}
        record["steps"]["prepare"]["original_config_sha256"] = "fixture-config"
        record["steps"]["verify_original"] = {"canonical_sha256": stage.hash_json(canonical)}
        driver.mounted_datastores.return_value = {
            "pgdata": ("pgdata-candidate", "selected-postgres", True),
            "redisdata": ("redisdata-original", "original-redis", False),
        }
        # Model interruption in the forward route before Compose sees a coherent pair.
        overlay.write_bytes(stage.encode({"volumes": stage.binding_overlay(old)}))
        module = SimpleNamespace(overlay_value=lambda value: {"volumes": stage.binding_overlay(value)},
                                 read_bindings=lambda: stage.decode(binding.read_bytes()),
                                 inspect_volumes=lambda _: {}, check_running=mock.Mock())

        def dc(_ops, action, *options, **kwargs):
            self.assertEqual(action, "up")
            self.assertEqual(stage.decode(binding.read_bytes()), old)
            self.assertEqual(stage.decode(overlay.read_bytes()), module.overlay_value(old))
            if kwargs.get("images") is not None:
                self.assertIn("--no-deps", options)

        driver.dc.side_effect = dc
        with mock.patch.multiple(stage, BINDINGS=binding, VOLUME_OVERLAY=overlay,
                read_record=lambda path: stage.decode(path.read_bytes()),
                current_release=lambda base: driver.original_ops if base == stage.OPS else original_recovery,
                verify_ops=mock.Mock(), verify_recovery=mock.Mock(), load_module=lambda *_: module,
                command=mock.DEFAULT, container_ids=lambda _: [], original_serving=mock.Mock()) as stubs:
            driver.recover_original(record)
        stubs["command"].assert_called_once_with([stage.DOCKER, "stop", "selected-postgres"], lock=None, timeout=120)
        module.check_running.assert_called_once_with(old)
        self.assertEqual(driver.dc.call_count, 2)
        self.assertTrue(record["original_reopened"])


class BondReceiptContracts(unittest.TestCase):
    def evidence(self, stage):
        value = {"format": 1, "scope": "production-bond-0031", "hostname": "test-host",
                 "source": "a" * 40, "archive_sha256": "b" * 64, "portfolio_id": 21, "user_id": 8,
                 "fills": [], "daily_review": {}, "recovery": {}}
        for count, (issue, side) in enumerate(((issue, side) for issue in stage.COHORTS.values()
                                               for side in ("buy", "sell")), start=1):
            buying = side == "buy"
            leg = {"trade_id": count, "idempotency_key": f"00000000-0000-0000-0000-{count:012d}",
                   "side": side, "issue_key": issue, "face": "100.00", "clean_amount": "98.00",
                   "accrued_interest": "1.00", "total": "99.00", "cash_before": "1000.00" if buying else "901.00",
                   "cash_delta": "-99.00" if buying else "99.00", "cash_after": "901.00" if buying else "1000.00",
                   "face_before": "0.00" if buying else "100.00", "face_after": "100.00" if buying else "0.00",
                   "basis_before": "0.00" if buying else "99.00", "basis_after": "99.00" if buying else "0.00",
                   "opens_at": "2026-12-07T14:30:00Z", "closes_at": "2026-12-07T21:00:00Z",
                   "preview_at": f"2026-12-07T15:0{count}:00Z", "executed_at": f"2026-12-07T15:0{count}:01Z",
                   "preview_expires_at": f"2026-12-07T15:0{count}:45Z", "confirmation_digest": str(count) * 64,
                   "input_digest": "c" * 64, "source_id": "test-source", "model_version": "test-model"}
            leg["history"] = {key: leg[key] for key in ("trade_id", "issue_key", "side", "face", "cash_delta")}
            leg["history"]["portfolio_id"] = value["portfolio_id"]
            leg["history_sha256"] = stage.hash_json(leg["history"])
            value["fills"].append(leg)
        value["replay"] = {"trade_ids": [1, 2, 3, 4], "before_sha256": "f" * 64, "after_sha256": "f" * 64}
        return value

    def test_receipt_requires_four_original_fills_and_scoped_history(self):
        stage = bond_stage()
        with mock.patch.object(stage.socket, "gethostname", return_value="test-host"):
            value = self.evidence(stage)
            self.assertEqual(stage.validate_live_pass(value, "a" * 40, "b" * 64), value["fills"])
            for alteration in ({"cash_delta": "-98.00"}, {"trade_id": 2}, {"history_sha256": "a" * 64},
                               {"executed_at": "2026-12-07T21:00:00Z"}, {"basis_after": "100.00"}):
                value = self.evidence(stage)
                value["fills"][0].update(alteration)
                with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                    stage.validate_live_pass(value, "a" * 40, "b" * 64)
            value = self.evidence(stage)
            value["replay"]["after_sha256"] = "4" * 64
            with self.assertRaises(ValueError):
                stage.validate_live_pass(value, "a" * 40, "b" * 64)

    def test_receipt_matches_exact_midpoint_prices_and_partial_basis_in_ledger(self):
        stage = bond_stage()
        value = self.evidence(stage)
        buy, sell = value["fills"][:2]
        buy.update({"clean_amount": "10.00", "accrued_interest": "0.01", "total": "10.01",
                    "cash_delta": "-10.01", "cash_after": "989.99",
                    "face_before": "100.00", "face_after": "200.00",
                    "basis_before": "10.00", "basis_after": "20.01"})
        sell.update({"clean_amount": "10.00", "accrued_interest": "0.01", "total": "10.01",
                     "cash_delta": "10.01", "cash_before": "989.99",
                     "face_before": "200.00", "face_after": "100.00",
                     "basis_before": "20.01", "basis_after": "10.01"})
        rows = []
        for index, leg in enumerate(value["fills"]):
            leg["history"]["cash_delta"] = leg["cash_delta"]
            leg["history_sha256"] = stage.hash_json(leg["history"])
            row = {key: data for key, data in leg.items() if key not in {"clean_amount", "accrued_interest", "total"}}
            row.update(clean_per_100="10.005" if index < 2 else "98.00",
                       dirty_per_100="10.005000000000000000000000000000001" if index < 2 else "99.00",
                       fact_cash_after=row["cash_after"])
            rows.append(row)
        rows.extend([{"cash": "1000.00"}, {"issue_key": sell["issue_key"], "quantity": "100.00", "basis": "10.01"}])

        def db_read(_args, *, data, lock):
            self.assertIn(b"f.clean_per_100::text, f.dirty_per_100::text", data)
            self.assertNotIn(b"round(", data)
            return b"\n".join(stage.encode(row) for row in rows)

        with mock.patch.object(stage.socket, "gethostname", return_value="test-host"):
            self.assertEqual(stage.validate_live_pass(value, "a" * 40, "b" * 64), value["fills"])
        with mock.patch.multiple(stage, inspect_service=lambda _: {"Id": "fixture-pg"}, command=db_read):
            stage.reconcile_database(value, None)
            for alteration in ({"cash_delta": "10.00"}, {"dirty_per_100": "10.005"}, {"fact_cash_after": "999.99"}):
                original = rows[1].copy()
                rows[1].update(alteration)
                with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                    stage.reconcile_database(value, None)
                rows[1] = original


class Contracts(unittest.TestCase):
    def test_retained_cutover_reads_its_authenticated_release_control(self):
        tree = ast.parse((HERE / 'selected-cutover.py').read_text())
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == '_integration')
        loop = next(node for node in ast.walk(function)
                    if isinstance(node, ast.For) and isinstance(node.iter, ast.Name)
                    and node.iter.id == 'names')
        assignment = loop.body[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            current, retained = root / 'current', root / 'authenticated'
            for path, value in ((current, 'current0017 refusal'),
                                (retained, 'immutable retained finite control')):
                (path / 'deploy').mkdir(parents=True)
                (path / 'deploy/deploy.sh').write_text(value)
            namespace = {'ROOT': current, 'tooling': retained, 'name': 'deploy/deploy.sh'}
            exec(compile(ast.fix_missing_locations(ast.Module(body=[assignment], type_ignores=[])),
                         '<actual-control-source>', 'exec'), namespace)
            self.assertEqual(namespace['text'], 'immutable retained finite control')

    def test_direct_compose_keeps_authenticated_images_after_env_rewrite(self):
        tree = ast.parse((HERE / 'selected-cutover.py').read_text())
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == '_integration')
        assignment = next(node for node in ast.walk(function)
                          if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == 'compose_env'
                                  for target in node.targets))
        image = 'sha256:' + 'd' * 64
        namespace = {'r': SimpleNamespace(ENV={'BIRJA_QUALIFIED_RUNTIME_IMAGE': 'untrusted',
                                               'BIRJA_QUALIFIED_MIGRATOR_IMAGE': 'untrusted'}),
                     'app': Path('/private/app'), 'release': Path('/private/release'),
                     'current': 'retained', 'qualified_images': {'retained': {'id': image}}}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[assignment], type_ignores=[])),
                     '<actual-selected-compose-environment>', 'exec'), namespace)
        for key in ('BIRJA_QUALIFIED_RUNTIME_IMAGE', 'BIRJA_QUALIFIED_MIGRATOR_IMAGE'):
            self.assertEqual(namespace['compose_env'][key], image)

    def test_selected_source_child_rechecks_exact_image_without_application_overlays(self):
        tree = ast.parse((HERE / 'selected-cutover.py').read_text())
        function = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == 'source_python')
        image = 'sha256:' + 'a' * 64
        source = 'b' * 40
        verify = mock.Mock(return_value=(Path('/private-retained-source'), image))
        call = mock.Mock(return_value=b'original-owned-evidence')
        namespace = {'f': SimpleNamespace(retained_runtime=verify),
                     'r': SimpleNamespace(BOOT='birja_ops_bootstrap'),
                     'lane': 'retained', 'current': source,
                     'qualified_images': {source: {'id': image}},
                     'app': Path('/unreadable-checkout'),
                     'seed': ['docker', 'run', '--rm', '-i', '--network', 'birja-ops-test_data'],
                     'call': call}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
                     '<actual-selected-source-child>', 'exec'), namespace)
        self.assertEqual(namespace['source_python']('assert original_evidence', 'birja_migrator'),
                         b'original-owned-evidence')
        verify.assert_called_once_with('retained')
        argv, code = call.call_args.args
        self.assertEqual(argv[-4:], ['--entrypoint', 'python', image, '-'])
        self.assertEqual(code, b'assert original_evidence')
        for option in ('-v', '--volume', '--mount', '--user'):
            self.assertNotIn(option, argv)
        verify.return_value = (Path('/private-retained-source'), 'sha256:' + 'c' * 64)
        call.reset_mock()
        with self.assertRaises(AssertionError):
            namespace['source_python']('assert original_evidence')
        call.assert_not_called()

    def test_private_clone_main_tracks_current_for_every_source_checkout(self):
        # Execute the actual fixture's branch preparation with real Git, so a
        # main push and detached PR checkout exercise the same contract.
        tree = ast.parse((HERE / 'selected-cutover.py').read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_integration')
        session = next(n for n in function.body if isinstance(n, ast.With))
        node = next(node for node in session.body if isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                    and node.value.func.id == 'git' and len(node.value.args) > 1
                    and isinstance(node.value.args[1], ast.Constant)
                    and node.value.args[1].value == '-B')
        setup = compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), '<actual-private-branch>', 'exec')
        for checkout in ('main', 'feature', 'detached'):
            with self.subTest(checkout=checkout), tempfile.TemporaryDirectory(prefix='birja-backup-test-git-') as directory:
                root = Path(directory)
                source, app, origin = root / 'source', root / 'app', root / 'origin'
                def git_at(path, *args):
                    return subprocess.check_output(['git', '-C', str(path), *args], stderr=subprocess.STDOUT, env=selected.r.ENV, text=True, timeout=30).strip()
                source.mkdir()
                git_at(source, 'init', '-b', 'main')
                for key, value in (('user.email', 'synthetic@example.invalid'), ('user.name', 'Synthetic')):
                    git_at(source, 'config', key, value)
                (source / 'fixture').write_text('original\n')
                git_at(source, 'add', 'fixture')
                git_at(source, 'commit', '-m', 'Original source')
                original = git_at(source, 'rev-parse', 'HEAD')
                if checkout == 'feature':
                    git_at(source, 'checkout', '-b', 'release-synthetic')
                elif checkout == 'detached':
                    git_at(source, 'checkout', '--detach')
                git_at(root, 'clone', '--no-hardlinks', str(source), str(app))
                for key, value in (('user.email', 'synthetic@example.invalid'), ('user.name', 'Synthetic')):
                    git_at(app, 'config', key, value)
                expected = original
                scope = {'git': lambda *args: git_at(app, *args), 'current': original}
                exec(setup, scope)
                self.assertEqual(scope['current'], expected)
                self.assertEqual(git_at(app, 'rev-parse', 'main'), expected)
                self.assertEqual(git_at(app, 'rev-parse', 'HEAD'), expected)
                self.assertEqual(git_at(app, 'status', '--porcelain'), '')
                git_at(root, 'clone', '--bare', str(app), str(origin))
                self.assertEqual(git_at(origin, 'rev-parse', 'main'), expected)
                self.assertEqual(git_at(source, 'rev-parse', 'main'), original)
                self.assertEqual(git_at(source, 'rev-parse', 'HEAD'), original)

    def test_runtime_cli_order_is_irrelevant_but_every_field_and_row_is_preserved(self):
        import json
        rows = [{'ID': 'one', 'ContainerName': 'backend', 'Tag': 'current',
                 'Repository': 'local', 'Created': 1, 'LastTagTime': 2,
                 'Platform': 'linux/amd64', 'Size': 3, 'extra': 'kept'},
                {'ID': 'two', 'ContainerName': 'scheduler', 'Tag': 'current'}]
        expected = selected.canonical_runtime_images(json.dumps(rows).encode())
        self.assertEqual(expected, selected.canonical_runtime_images(json.dumps(rows[::-1]).encode()))
        self.assertEqual(expected, selected.canonical_runtime_images(('\n'.join(json.dumps(x) for x in rows[::-1])).encode()))
        for field in rows[0]:
            changed = copy.deepcopy(rows)
            changed[0][field] = 'different'
            with self.assertRaisesRegex(AssertionError, 'preservation'):
                selected.assert_preserved(expected, selected.canonical_runtime_images(json.dumps(changed).encode()))
        for changed in (rows[:1], rows + [rows[0]]):
            self.assertNotEqual(expected, selected.canonical_runtime_images(json.dumps(changed).encode()))
        for invalid in (b'[]', b'null', b'"text"', b'[1]'):
            with self.assertRaises(ValueError):
                selected.canonical_runtime_images(invalid)

    def test_pinned_server_transition_keeps_all_financial_and_identity_oracles(self):
        before = {'server_version': '18.6 (Debian 18.6-1)', 'cash': '10.00',
                  'schema': {'authority': ['fixed']}, 'tables': {'payment': 'original'}}
        after = {**before, 'server_version': '18.7'}
        original = (before, {'users': b'2|t'})
        selected.assert_current0014_financial(original, (after, {'users': b'2|t'}))
        for changed in ({**after, 'cash': '9.00'},
                        {**after, 'schema': {'authority': ['forged']}},
                        {**after, 'tables': {'payment': 'new'}}):
            with self.assertRaisesRegex(AssertionError, 'preservation'):
                selected.assert_current0014_financial(original, (changed, {'users': b'2|t'}))
        with self.assertRaisesRegex(AssertionError, 'preservation'):
            selected.assert_current0014_financial(original, (after, {'users': b'3|t'}))
        for version in ('18.6', '18.70', '18.8', '19.0'):
            with self.assertRaisesRegex(AssertionError, 'candidate server version'):
                selected.assert_current0014_financial(original, ({**after, 'server_version': version}, {'users': b'2|t'}))

    def test_source_role_config_obeys_synthetic_private_root_contract(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='birja-backup-test-') as directory:
            root = Path(directory)
            (root / 'etc').mkdir()
            roles = {'project': 'birja-ops-test', 'db_name': 'birja_source_test',
                     'bootstrap': 'birja_ops_bootstrap', 'password_files': {}}
            for role, char in (('app', 'a'), ('scheduler', 'b'), ('migrator', 'c')):
                source = root / 'etc' / role
                source.write_text(char * 64)
                roles['password_files'][role] = str(source)
            path = selected.source_role_config(root, roles)
            import json
            config = json.loads(path.read_text())
            self.assertEqual(path, root / 'roles.json')
            self.assertEqual(config.keys(), roles.keys())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for role, source in roles['password_files'].items():
                credential = Path(config['password_files'][role])
                self.assertEqual(credential, root / role)
                self.assertEqual(credential.stat().st_mode & 0o777, 0o600)
                self.assertEqual(credential.read_bytes(), Path(source).read_bytes())

    def test_current_lane_runs_replay_refusal_and_failed_attempt_recovery(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'history').mkdir()
            (root/'history/deploys.log').write_bytes(b'unchanged log')
            (root/'web').mkdir()
            (root/'web/current').symlink_to('release')
            evidence = root/'runtime-evidence'
            evidence.mkdir(mode=0o700)
            canonical = {'revision':'0014', 'cash':'10.00', 'authority':['fixed'], 'server_version':'18.7'}
            identities = {'users':b'2|t'}
            events = []
            def compose(*args, **kw):
                events.append(args)
                if args[0] == 'images':
                    return b'[{"ID":"stable","ContainerName":"backend","Tag":"current"}]'
                if args[0] == 'run':
                    return b'runtime_current_mixed_history=true revision0014=true verified_tls=true scheduler_quarantine=true'
                return b'stable'
            def target(argv, ok=True):
                events.append(('target',ok))
                if ok:
                    (root/'history/deploy.pending').unlink()
                    return SimpleNamespace(stdout=b'Rolling back', stderr=b'')
                return SimpleNamespace(stdout=b'', stderr=b'application_schema_incompatible=true')
            @contextlib.contextmanager
            def restored(*args):
                events.append(('restored',))
                yield
            kwargs = dict(session=object(), current='tested', old='old', app=root,
                          root=root, launcher=root/'launcher', target=target,
                          git=lambda *a:'tested', dc=['docker'], compose_env={}, compose=compose,
                          originals={'volume':'fingerprint'}, fingerprint=lambda n:'fingerprint', retained={},
                          original_canonical={**canonical, 'server_version':'18.6'}, original_identity=identities,
                          runtime_saved='r'*64, dividend_saved='d'*64, inherited=9)
            with mock.patch.object(selected.r, 'canonical', return_value=canonical), \
                 mock.patch.object(selected.tempfile, 'mkdtemp', return_value=str(evidence)), \
                 mock.patch.object(selected.r, 'sql', return_value=b'2|t'), \
                 mock.patch.object(selected.r, 'restored', side_effect=restored), \
                 mock.patch.object(selected.r, 'verify') as verify, \
                 mock.patch.object(selected.f, 'runtime_program', return_value='runtime'), \
                 mock.patch.object(selected.f, 'dividend_program', return_value='dividend'), \
                 mock.patch.object(selected.f, 'runtime_receipt_digest', return_value='r'*64), \
                 mock.patch.object(selected.f, 'dividend_digest', return_value='d'*64), \
                 mock.patch.object(selected.f, 'recovery_roundtrip') as recovery, \
                 redirect_stdout(io.StringIO()):
                selected.current0014_checks(**kwargs)
                self.assertTrue((evidence/'before-runtime-raw.json').is_file())
                self.assertEqual((evidence/'before-snapshot.json').read_bytes(), (evidence/'after-snapshot.json').read_bytes())
                self.assertEqual(verify.call_count,4)
                self.assertEqual(events.count(('restored',)),2)
                self.assertEqual([event for event in events if event[0]=='target'], [('target',False),('target',True)])
                recovery.assert_called_once_with(kwargs['session'],source_revision='0014',source_release='tested',inherited=9)
                # Independent full canonical and dumped-sequence failures must
                # abort before any success/refusal/rollback transition.
                for altered in ({**canonical,'cash':'9.00'}, {**canonical,'authority':['forged']}):
                    with mock.patch.object(selected.r,'canonical',return_value=altered), self.assertRaisesRegex(AssertionError,'preservation'):
                        selected.current0014_checks(**kwargs)
                with mock.patch.object(selected.r,'sql',return_value=b'3|t'), self.assertRaisesRegex(AssertionError,'preservation'):
                    selected.current0014_checks(**kwargs)

    def test_dispatch_forwards_exact_archive_and_keeps_lanes_distinct(self):
        archive = Path('/tmp/birja-backup-test-offline/recovery.tar')
        with mock.patch.object(selected, '_integration') as run:
            selected.integration(archive)
            selected.integration_current0014(archive)
        self.assertEqual(run.call_args_list, [mock.call(archive, current0014=False), mock.call(archive, current0014=True)])

    def test_refusal_requires_reason_and_exact_state(self):
        state = {'canonical': {'cash': '10.00'}, 'identity': [2, True], 'web': 'release', 'containers': ['a']}
        result = SimpleNamespace(stderr=b'application_schema_incompatible=true')
        target = mock.Mock(return_value=result)
        with redirect_stdout(io.StringIO()):
            selected.refused_rollback(target, Path('/tmp/launcher'), lambda: copy.deepcopy(state))
        target.assert_called_once_with(['/tmp/launcher', '--rollback'], ok=False)
        for stderr in (b'', b'connection failed', b'datastore_bindings_failed=true'):
            target.return_value = SimpleNamespace(stderr=stderr)
            with self.assertRaisesRegex(AssertionError, 'wrong rollback refusal'):
                selected.refused_rollback(target, Path('/tmp/launcher'), lambda: state)
        target.return_value = result
        for key, value in [('canonical', {'cash':'9.00'}), ('identity', [3,True]), ('web','changed'), ('containers',['b'])]:
            changed = {**state, key:value}
            with self.assertRaisesRegex(AssertionError, 'preservation'):
                selected.refused_rollback(target, Path('/tmp/launcher'), mock.Mock(side_effect=[copy.deepcopy(state), changed]))

    def test_finally_executes_owned_cleanup_after_failure(self):
        # Execute the actual scenario finally body, not a duplicate checklist.
        tree = ast.parse((HERE / 'selected-cutover.py').read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_integration')
        block = next(n for n in ast.walk(function) if isinstance(n, ast.Try) and n.finalbody)
        cleanup = compile(ast.fix_missing_locations(ast.Module(body=block.finalbody, type_ignores=[])), '<actual-finally>', 'exec')
        calls = []
        server, held = mock.Mock(), mock.Mock()
        scope = dict(server=server, held=held, dc=['candidate'], dc0=['source'], compose_env={},
                     call=lambda argv, **kw: calls.append(argv) or b'',
                     r=SimpleNamespace(compose=lambda project:[project]),
                     owned=['owned-pg','owned-redis'], PROJECT='birja-ops-test', current0014=True)
        output = io.StringIO()
        with redirect_stdout(output):
            try:
                raise RuntimeError('synthetic operation failure')
            except RuntimeError:
                pass
            finally:
                exec(cleanup, scope)
        server.server_close.assert_called_once()
        held.close.assert_called_once()
        self.assertIn(['candidate','down','--remove-orphans'], calls)
        self.assertIn(['birja-restore-check','down','-v','--remove-orphans'], calls)
        for volume in scope['owned']:
            self.assertIn(['/usr/bin/docker','volume','rm',volume], calls)
        for kind in ('container','network','volume'):
            self.assertIn(['/usr/bin/docker',kind,'ls','-q','--filter','label=com.docker.compose.project=birja-ops-test'], calls)
        self.assertIn('selected0014_cleanup_complete=true revision0014=true', output.getvalue())
        scope['call'] = lambda *a, **kw:b'leftover'
        with redirect_stdout(io.StringIO()), self.assertRaises(AssertionError):
            exec(cleanup, scope)


if __name__ == '__main__':
    unittest.main()
