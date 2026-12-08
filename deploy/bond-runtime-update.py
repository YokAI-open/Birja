#!/usr/bin/env python3
"""A 0031 runtime update with the same live datastores and verified recovery.

The retained deployment entrypoint passes its verified staging functions. The
operator supplies an exact reviewed request and the corresponding hosted receipt.
This path does not run migrations, provision volumes, or restore into production.
"""

import hashlib
import os
import socket
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

SCOPE = "production-bond-runtime-0031"
DEPLOY_MODE = "bond-0031-runtime-update"
REQUEST_KEYS = {
    "format",
    "approved_host",
    "release",
    "previous_release",
    "hosted_run_id",
    "archive_sha256",
    "receipt_sha256",
    "previous_archive_sha256",
    "previous_ops_sha256",
    "previous_backup_config_sha256",
    "preflight_snapshot_id",
    "initial_maintenance_sha256",
    "volumes",
}
RECEIPT_KEYS = {
    "format",
    "scope",
    "hostname",
    "source",
    "tree",
    "request_sha256",
    "ops_sha256",
    "archive_sha256",
    "runtime",
    "backup_config_sha256",
    "volumes",
    "initial_maintenance_sha256",
    "predecessor",
    "predecessor_restore",
    "successor_restore",
}
RESTORE_KEYS = ("snapshot_id", "manifest_sha256", "dump_sha256")
FIXED_SOURCE = (
    "frontend",
    ":(exclude,glob)frontend/e2e/**",
    "docker-compose.prod.yml",
    "deploy/db-security.compose.yml",
    "deploy/db",
    "deploy/nginx",
    "deploy/datastore-bindings.py",
    "deploy/datastores",
    "backend/alembic",
    "backend/Dockerfile",
    "backend/uv.lock",
    "backend/pyproject.toml",
    "backend/app/db",
    "backend/app/models",
)
FAILURES = (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError)
WEB = Path("/var/www/birja")


def upkeep(stage):
    return stage.OPS / "bond-runtime-update"


def initial_path(stage):
    return stage.OPS / "bond-cutover/maintenance.json"


def validate_volumes(stage, actual):
    stage.require(isinstance(actual, dict) and set(actual) == set(stage.DATASTORES))
    for value in actual.values():
        stage.require(set(value) == {"name", "created_at", "driver", "scope"})
        stage.require(value["driver"] == value["scope"] == "local")
        stage.require(isinstance(value["name"], str) and stage.offset_datetime(value["created_at"]))
    stage.require(len({value["name"] for value in actual.values()}) == 2)


def validate_request(stage, request, tested_source):
    stage.require(
        set(request) == REQUEST_KEYS and type(request["format"]) is int and request["format"] == 1
    )
    stage.require(request["approved_host"] == socket.gethostname())
    stage.require(request["release"] == tested_source and stage.hex_id(tested_source, 40))
    stage.require(
        stage.hex_id(request["previous_release"], 40)
        and request["previous_release"] != tested_source
    )
    stage.require(type(request["hosted_run_id"]) is int and request["hosted_run_id"] > 0)
    for key in REQUEST_KEYS:
        if key.endswith("_sha256"):
            stage.require(stage.hex_id(request[key]))
    stage.require(request["archive_sha256"] != request["previous_archive_sha256"])
    stage.require(stage.hex_id(request["preflight_snapshot_id"]))
    validate_volumes(stage, request["volumes"])
    return request


def verify_preflight_backup(stage, request, backup, config, lock):
    expected = request["previous_backup_config_sha256"]
    stage.require(backup.config_digest(config) == expected)
    recovery = stage.current_release(stage.RECOVERY, request["previous_archive_sha256"])
    snapshot = request["preflight_snapshot_id"]
    result = stage.command(
        ["/usr/bin/python3", "-IB", recovery / "deploy/backup-snapshot.py", "recovery-gate",
         "--snapshot", snapshot, "--source-release", request["previous_release"],
         "--source-revision", "0031", "--bundle-sha", recovery.name],
        env={**stage.ENV, "BIRJA_BACKUP_LOCK_FD": str(lock.fileno())},
        lock=lock,
        timeout=240,
    )
    stage.require(result.strip() == f"recovery_verified=true id={snapshot}".encode())
    stage.require(backup.config_digest(backup.load_config([])) == expected)


def validate_restore(stage, proof, source, archive):
    stage.require(
        set(proof)
        == set(RESTORE_KEYS) | {"source", "archive_sha256", "data_epoch", "restored_epoch"}
    )
    stage.require(proof["source"] == source and proof["archive_sha256"] == archive)
    stage.require(all(stage.hex_id(proof[key]) for key in RESTORE_KEYS))
    stage.require(type(proof["restored_epoch"]) is int and type(proof["data_epoch"]) is int)
    stage.require(0 < proof["data_epoch"] <= proof["restored_epoch"] <= time.time())


def active_receipt(stage):
    path = upkeep(stage) / "current.json"
    if not path.exists() and not path.is_symlink():
        return None
    received = stage.read_record(path)
    stage.require(
        set(received) == RECEIPT_KEYS
        and type(received["format"]) is int
        and received["format"] == 1
    )
    stage.require(received["scope"] == SCOPE and received["hostname"] == socket.gethostname())
    stage.require(stage.hex_id(received["source"], 40) and stage.hex_id(received["tree"], 40))
    for key in RECEIPT_KEYS:
        if key.endswith("_sha256"):
            stage.require(stage.hex_id(received[key]))
    stage.require(
        received["runtime"].startswith("sha256:") and stage.hex_id(received["runtime"][7:])
    )
    prior = received["predecessor"]
    stage.require(
        set(prior)
        == {"source", "runtime", "ops_sha256", "archive_sha256", "backup_config_sha256", "mode"}
    )
    stage.require(stage.hex_id(prior["source"], 40) and prior["source"] != received["source"])
    stage.require(prior["runtime"].startswith("sha256:") and stage.hex_id(prior["runtime"][7:]))
    stage.require(prior["mode"] in {"bond-0031-cutover", DEPLOY_MODE})
    for key in ("ops_sha256", "archive_sha256", "backup_config_sha256"):
        stage.require(stage.hex_id(prior[key]) and prior[key] != received[key])
    validate_volumes(stage, received["volumes"])
    validate_restore(
        stage, received["predecessor_restore"], prior["source"], prior["archive_sha256"]
    )
    validate_restore(
        stage, received["successor_restore"], received["source"], received["archive_sha256"]
    )
    stage.require(
        received["predecessor_restore"]["restored_epoch"]
        <= received["successor_restore"]["data_epoch"]
    )
    stage.require(
        stage.read_record(upkeep(stage) / received["source"] / "completed.json") == received
    )
    stage.require(
        stage.digest(stage.protected(initial_path(stage), private=True))
        == received["initial_maintenance_sha256"]
    )
    return received


class RuntimeUpdate:
    def __init__(
        self, stage, request, archive, tree, context, backup, lock, stage_ops, activate_ops
    ):
        self.stage = stage
        self.request = request
        self.archive = archive
        self.tree = tree
        self.context = context
        self.backup = backup
        self.lock = lock
        self.stage_ops = stage_ops
        self.activate_ops = activate_ops
        self.source = request["release"]
        self.directory = upkeep(stage) / self.source
        self.progress = self.directory / "transition.json"
        self.images = self.directory / "images.json"
        self.prior_images = self.directory / "previous-images.json"
        self.prior_ops = stage.OPS / "releases" / request["previous_ops_sha256"]
        self.prior_recovery = stage.RECOVERY / "releases" / request["previous_archive_sha256"]
        self.next_recovery = stage.RECOVERY / "releases" / request["archive_sha256"]
        self.datastore_ops = stage.cutover_datastore_ops()

    def record(self, value):
        self.backup.atomic(self.progress, value)

    def assert_lock(self):
        with self.backup.acquire_operation_lock(self.stage.LOCK, str(self.lock.fileno())):
            pass

    def compose(self, ops, images, *args, data=None, timeout=120):
        stage = self.stage
        command, env, _ = stage.render(ops, image_overlay=images, lock=self.lock)
        return stage.command([*command, *args], env=env, data=data, timeout=timeout, lock=self.lock)

    def target_config(self, ops, images, binding, runtime):
        stage = self.stage
        module = stage.load_module("runtime_bindings", ops / "deploy/datastore-bindings.py")
        _, _, config = stage.render(ops, image_overlay=images, lock=self.lock)
        stage.verify_effective(config, binding, module, runtime=runtime)
        return config

    def volumes(self, binding):
        stage = self.stage
        # PostgreSQL keeps the HBA mount created by the original cutover.
        module = stage.load_module(
            "runtime_volume_bindings", self.datastore_ops / "deploy/datastore-bindings.py"
        )
        stage.require(module.read_bindings() == binding)
        module.inspect_volumes(binding)
        module.check_running(binding)
        stage.require(stage.read_record(stage.VOLUME_OVERLAY) == module.overlay_value(binding))
        return {
            service: stage.inspect_service(service)["Id"]
            for service, _ in stage.DATASTORES.values()
        }

    def verify_fixed_source(self):
        stage = self.stage
        git = stage.verified_checkout(stage.ROOT, self.source)
        stage.command(
            [*git, "merge-base", "--is-ancestor", self.request["previous_release"], self.source]
        )
        stage.require(
            not stage.command(
                [
                    *git,
                    "diff",
                    "--name-only",
                    self.request["previous_release"],
                    self.source,
                    "--",
                    *FIXED_SOURCE,
                ]
            )
        )

    def renderer(self, config, ops):
        original = str(ops)

        def normalize(item):
            if isinstance(item, dict):
                return {key: normalize(value) for key, value in item.items()}
            if isinstance(item, list):
                return [normalize(value) for value in item]
            if isinstance(item, str) and (item == original or item.startswith(original + "/")):
                return item[len(original) :]
            return item

        compared = normalize(config)
        for name in self.stage.ROLES:
            del compared["services"][name]["image"]
        return compared

    def frontend(self, expected=None):
        stage = self.stage
        pointer = WEB / "current"
        target = pointer.resolve(strict=True)
        stage.require(pointer.is_symlink() and pointer.lstat().st_uid == 0)
        stage.require(target.parent == WEB / "releases" and " " not in str(target))
        stage.protected(target, directory=True)
        result = {"path": str(target), "sha256": stage.hash_json(stage.filesystem_evidence(target))}
        if expected is not None:
            stage.require(result == expected)
        return result

    def prepare(self, prior_report, prior_config):
        stage = self.stage
        stage.require(prior_report["revision"] == "0031" and prior_report["runtime_ready"])
        stage.require(prior_report["source"] == self.request["previous_release"])
        stage.require(prior_report["volumes"] == self.request["volumes"])
        stage.require(stage.current_release(stage.OPS) == self.prior_ops)
        stage.require(stage.current_release(stage.RECOVERY) == self.prior_recovery)
        stage.require(prior_config["release"] == self.request["previous_release"])
        manifest = str(self.prior_ops / "MANIFEST.json")
        stage.require(prior_config["recovery_files"].count(manifest) == 1)
        stage.require(str(stage.BINDINGS) in prior_config["recovery_files"])
        stage.require(
            stage.digest(stage.protected(initial_path(stage), private=True))
            == self.request["initial_maintenance_sha256"]
        )
        self.verify_fixed_source()
        original = stage.load_module(
            "previous_runtime_bindings", self.prior_ops / "deploy/datastore-bindings.py"
        )
        binding = original.read_bindings()
        ids = self.volumes(binding)
        frontend = self.frontend()
        preserved = stage.read_record(initial_path(stage))["steps"]["prepare"]
        stage.require(
            frontend == {"path": preserved["frontend"], "sha256": preserved["frontend_sha256"]}
        )
        previous_runtime = prior_report["runtime"]
        runtime = stage.build_runtime(stage.ROOT, self.source, self.context)
        stage.require(runtime != previous_runtime)
        ops = self.stage_ops(stage.ROOT, self.source, bond=True)
        stage.verify_ops(ops, self.source)
        restore = stage.load_module(
            "runtime_update_restore", stage.ROOT / "deploy/verify-restore.py"
        )
        stage.require(
            restore.bundle_stage(self.archive, self.request["archive_sha256"]) == self.next_recovery
        )
        stage.verify_recovery(self.next_recovery, version=10)
        for path, image in ((self.prior_images, previous_runtime), (self.images, runtime)):
            self.backup.atomic(
                path,
                {
                    "services": {
                        name: {"image": image, "pull_policy": "never"} for name in stage.ROLES
                    }
                },
            )
        previous = self.target_config(self.prior_ops, self.prior_images, binding, previous_runtime)
        candidate = self.target_config(ops, self.images, binding, runtime)
        normalized = self.renderer(candidate, ops)
        stage.require(self.renderer(previous, self.prior_ops) == normalized)
        candidate_manifest = str(ops / "MANIFEST.json")
        stage.require(candidate_manifest not in prior_config["recovery_files"])
        next_config = prior_config | {
            "release": self.source,
            "recovery_files": [
                candidate_manifest if name == manifest else name
                for name in prior_config["recovery_files"]
            ],
        }
        mode = stage.protected(stage.STATE / "deploys.log").read_text().splitlines()[-1].split()[3]
        stage.require(mode in {"bond-0031-cutover", DEPLOY_MODE})
        return {
            "request_sha256": stage.hash_json(self.request),
            "tree": self.tree,
            "ops_sha256": ops.name,
            "runtime": runtime,
            "binding": binding,
            "datastores": ids,
            "frontend": frontend,
            "admission": prior_report["admission"],
            "dividends": prior_report["dividends"],
            "next_backup_config_sha256": self.backup.config_digest(next_config),
            "compose_sha256": stage.hash_json(normalized),
            "predecessor": {
                "source": prior_report["source"],
                "runtime": previous_runtime,
                "mode": mode,
                "ops_sha256": self.prior_ops.name,
                "archive_sha256": self.prior_recovery.name,
                "backup_config_sha256": self.backup.config_digest(prior_config),
            },
            "writers_may_have_started": False,
        }

    def require_writers_off(self):
        for name in self.stage.WRITERS:
            if self.stage.container_ids(name):
                self.stage.inspect_service(name, running=False)

    def canonical(self):
        query = (
            "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n"
            + self.backup.schema_guard_sql("0031")
            + self.backup.manifest_sql("0031")
            + "\nROLLBACK;\n"
        )
        rows = self.compose(
            self.prior_ops,
            self.prior_images,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "birja",
            "-d",
            "birja",
            data=query.encode(),
        ).splitlines()
        self.stage.require(len(rows) == 1)
        manifest = self.stage.decode(rows[0])
        self.stage.require(manifest["revision"] == "0031")
        # Both writers are fenced. Read the actual SEQUENCE SET records without executing dump SQL.
        sequences = self.compose(
            self.prior_ops,
            self.prior_images,
            "exec",
            "-T",
            "postgres",
            "pg_dump",
            "--data-only",
            "-U",
            "birja",
            "-d",
            "birja",
            *(f"--table=public.{table}_id_seq" for table in self.backup.identity_tables("0031")),
        )
        manifest["identity_state"] = self.backup.dump_identity_state(sequences, "0031")
        self.backup.validate_manifest(manifest)
        return manifest

    def recover(self, recovery, ops, release, threshold):
        stage = self.stage
        stage.require(stage.current_release(stage.RECOVERY) == recovery)
        worker = stage.load_module("exact_snapshot_worker", recovery / "deploy/backup-snapshot.py")
        env = stage.compose_environment(ops, self.lock)
        latest = stage.STATE / "backup"
        stage.command(["/usr/local/sbin/birja-backup"], env=env, lock=self.lock, timeout=3600)
        finished = worker.read_state(latest, "last-success.json")
        stage.require(finished == worker.read_state(latest, "last-attempt.json"))
        snapshot = finished["snapshot_id"]
        stage.require(
            stage.hex_id(snapshot)
            and finished["ok"] is True
            and finished["data_epoch"] >= threshold
        )
        stage.command(
            ["/usr/local/sbin/birja-restore-check", "--snapshot", snapshot, "--approved-clone"],
            env=env,
            lock=self.lock,
            timeout=3600,
        )
        output = stage.command(
            [
                "/usr/bin/python3",
                "-IB",
                recovery / "deploy/backup-snapshot.py",
                "recovery-gate",
                "--snapshot",
                snapshot,
                "--source-release",
                release,
                "--source-revision",
                "0031",
                "--bundle-sha",
                recovery.name,
            ],
            env=env,
            lock=self.lock,
            timeout=240,
        )
        stage.require(output.strip() == f"recovery_verified=true id={snapshot}".encode())
        restored = worker.read_state(latest, "restore-last-success.json")
        stage.require(restored == worker.read_state(latest, "restore-last-attempt.json"))
        result = {key: restored[key] for key in RESTORE_KEYS} | {
            "archive_sha256": recovery.name,
            "source": release,
            "restored_epoch": restored["completed_epoch"],
            "data_epoch": finished["data_epoch"],
        }
        stage.require(restored["ok"] is True and restored["snapshot_id"] == snapshot)
        validate_restore(stage, result, release, recovery.name)
        return result

    def freeze(self, record):
        stage = self.stage
        stage.require(stage.current_release(stage.OPS) == self.prior_ops)
        stage.require(stage.current_release(stage.RECOVERY) == self.prior_recovery)
        stage.require(self.volumes(record["binding"]) == record["datastores"])
        stage.require(
            record["predecessor"]["backup_config_sha256"]
            == self.backup.config_digest(self.backup.load_config([]))
        )
        for service in stage.WRITERS:
            stage.require(
                stage.inspect_service(service, running=None)["Image"]
                == record["predecessor"]["runtime"]
            )
        record["fence_intent"] = int(time.time())
        self.record(record)
        self.compose(self.prior_ops, self.prior_images, "stop", *stage.WRITERS)
        self.require_writers_off()
        seed = self.canonical()
        established = self.recover(
            self.prior_recovery,
            self.prior_ops,
            self.request["previous_release"],
            record["fence_intent"],
        )
        raw = self.backup.Job(self.backup.load_config([])).restic(
            "dump", established["snapshot_id"], "/manifest.json"
        )
        stage.require(hashlib.sha256(raw).hexdigest() == established["manifest_sha256"])
        saved = self.backup.strict_json(raw)
        stage.require(
            all(saved[key] == value for key, value in seed.items()) and seed == self.canonical()
        )
        self.require_writers_off()
        stage.require(self.volumes(record["binding"]) == record["datastores"])
        return established

    def verify_target(self, ops, record):
        stage = self.stage
        config = self.target_config(ops, self.images, record["binding"], record["runtime"])
        stage.require(stage.hash_json(self.renderer(config, ops)) == record["compose_sha256"])
        return config

    def probe_roles(self, ops, record):
        stage = self.stage
        config = self.verify_target(ops, record)
        ca = stage.protected(Path("/etc/birja/db-tls/ca.crt"))
        for service, role in stage.ROLES.items():
            url = config["services"][service]["environment"]["DATABASE_URL"]
            outcome = stage.command(
                [
                    stage.DOCKER,
                    "run",
                    "--rm",
                    "--pull",
                    "never",
                    "--network",
                    "birja-prod_data",
                    "--read-only",
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges",
                    "--mount",
                    f"type=bind,source={ca},target={stage.SSL_CA},readonly",
                    "-i",
                    "--entrypoint",
                    "python",
                    record["runtime"],
                    "-c",
                    stage.ROLE_PROBE,
                ],
                data=stage.encode(url),
                lock=self.lock,
            )
            stage.require(stage.decode(outcome) == [role, True, "0031"])

    def checkout(self, record):
        stage = self.stage
        previous = record["predecessor"]["source"]
        git, head, present = stage.serving_checkout(self.lock, launcher_may_be_absent=True)
        stage.require(head in (previous, self.source))
        launcher = stage.APP / "deploy/deploy.sh"
        try:
            if head != self.source:
                stage.command(
                    [*git, "fetch", "--no-tags", stage.ROOT, self.source],
                    lock=self.lock,
                    timeout=120,
                )
                if present:
                    launcher.unlink()
                stage.command(
                    [*git, "checkout", "--detach", self.source], lock=self.lock, timeout=120
                )
        finally:
            if not launcher.exists() and not launcher.is_symlink():
                stage.install_legacy_launcher(launcher)
        _, selected, _ = stage.serving_checkout(self.lock)
        stage.require(selected == self.source)
        stage.require(
            stage.command([*git, "rev-parse", "HEAD^{tree}"], lock=self.lock).decode().strip()
            == self.tree
        )

    def stamp_deploy(self, record):
        stage = self.stage
        log = stage.protected(stage.STATE / "deploys.log")
        target = self.frontend(record["frontend"])["path"]
        lines = log.read_text().splitlines()
        units = lines[-1].split()
        if units[1:] == [self.source, target, DEPLOY_MODE]:
            return
        stage.require(len(units) == 4 and units[1] == self.request["previous_release"])
        stage.require(units[2:] == [target, record["predecessor"]["mode"]])
        with log.open("a") as output:
            now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            output.write(f"{now} {self.source} {target} {DEPLOY_MODE}\n")
            output.flush()
            os.fsync(output.fileno())

    def activate_recovery(self, ops, record):
        stage = self.stage
        self.assert_lock()
        stage.require(
            stage.current_release(stage.OPS) == ops and record["writers_may_have_started"] is True
        )
        active = stage.current_release(stage.RECOVERY)
        stage.require(active in (self.prior_recovery, self.next_recovery))
        stage.verify_recovery(self.prior_recovery, version=10)
        stage.verify_recovery(self.next_recovery, version=10)
        restore = stage.load_module(
            "runtime_update_restore", stage.ROOT / "deploy/verify-restore.py"
        )
        inventory = restore.bundle_verify(
            self.archive, self.next_recovery.name, restore.BOND_RECOVERY_PROFILE
        )
        restore._verify_staged_bundle(
            self.archive, self.next_recovery.name, self.next_recovery, inventory
        )
        restore.loaded_recovery_image(successor=True)
        restore.closure_source(stage.ROOT, revision="0031", allow_successor=False)
        config = stage.read_record(stage.BACKUP_CONFIG)
        prior_manifest = str(self.prior_ops / "MANIFEST.json")
        manifest = str(ops / "MANIFEST.json")
        if config["release"] == self.request["previous_release"]:
            stage.require(active == self.prior_recovery)
            stage.require(
                self.backup.config_digest(self.backup.load_config([]))
                == record["predecessor"]["backup_config_sha256"]
            )
            stage.require(
                config["recovery_files"].count(prior_manifest) == 1
                and manifest not in config["recovery_files"]
            )
            config["recovery_files"] = [
                manifest if name == prior_manifest else name for name in config["recovery_files"]
            ]
            config["release"] = self.source
            self.backup.atomic(stage.BACKUP_CONFIG, config)
        stage.require(
            config["release"] == self.source and config["recovery_files"].count(manifest) == 1
        )
        stage.require(str(stage.BINDINGS) in config["recovery_files"])
        stage.require(
            self.backup.config_digest(self.backup.load_config([]))
            == record["next_backup_config_sha256"]
        )
        if active != self.next_recovery:
            restore._activate_recovery_link(stage.RECOVERY, self.next_recovery, resumable=True)
        stage.require(stage.current_release(stage.RECOVERY) == self.next_recovery)
        worker = stage.load_module(
            "new_runtime_worker", self.next_recovery / "deploy/backup-snapshot.py"
        )
        binding = worker.recovery_binding(worker.load_config([]))
        stage.require(binding["bundle_sha256"] == self.next_recovery.name)
        stage.require(binding["config_sha256"] == record["next_backup_config_sha256"])
        return binding["config_sha256"]

    def continue_update(self, record):
        stage = self.stage
        self.assert_lock()
        expected = stage.hash_json(self.request)
        stage.require(record["request_sha256"] == expected and record["tree"] == self.tree)
        stage.require(
            stage.hex_id(record["ops_sha256"]) and type(record["writers_may_have_started"]) is bool
        )
        stage.require(
            stage.digest(stage.protected(initial_path(stage), private=True))
            == self.request["initial_maintenance_sha256"]
        )
        self.verify_fixed_source()
        ops = stage.OPS / "releases" / record["ops_sha256"]
        stage.verify_ops(ops, self.source)
        stage.verify_ops(self.prior_ops, self.request["previous_release"])
        self.verify_target(ops, record)
        stage.require(self.volumes(record["binding"]) == record["datastores"])
        if not record["writers_may_have_started"]:
            try:
                restore = self.freeze(record)
                self.probe_roles(ops, record)
                record["predecessor_restore"] = restore
                record["writers_may_have_started"] = True
                self.record(record)
            except FAILURES:
                if not record["writers_may_have_started"] and "fence_intent" in record:
                    stage.require(
                        self.volumes(record["binding"]) == record["datastores"]
                    )
                    self.compose(
                        self.prior_ops,
                        self.prior_images,
                        "up",
                        "-d",
                        "--wait",
                        "--no-build",
                        "--no-deps",
                        *stage.WRITERS,
                        timeout=240,
                    )
                    status = stage.serving_evidence(
                        self.prior_ops,
                        self.request["previous_release"],
                        record["predecessor"]["runtime"],
                        self.lock,
                        image_overlay=self.prior_images,
                        deploy_mode=record["predecessor"]["mode"],
                        datastore_ops=self.datastore_ops,
                    )
                    stage.require(
                        status["runtime_ready"] and status["volumes"] == self.request["volumes"]
                    )
                raise
        validate_restore(
            stage,
            record["predecessor_restore"],
            self.request["previous_release"],
            self.prior_recovery.name,
        )
        for name in stage.WRITERS:
            if stage.container_ids(name):
                running = stage.inspect_service(name, running=None)
                stage.require(
                    running["Image"] in (record["runtime"], record["predecessor"]["runtime"])
                )
                stage.require(
                    not running["State"]["Running"] or running["Image"] == record["runtime"]
                )
        self.probe_roles(ops, record)
        self.checkout(record)
        self.activate_ops(ops)
        self.compose(
            ops,
            self.images,
            "up",
            "-d",
            "--wait",
            "--no-build",
            "--no-deps",
            *stage.WRITERS,
            timeout=240,
        )
        self.stamp_deploy(record)
        status = stage.serving_evidence(
            ops,
            self.source,
            record["runtime"],
            self.lock,
            image_overlay=self.images,
            deploy_mode=DEPLOY_MODE,
            datastore_ops=self.datastore_ops,
        )
        stage.require(status["runtime_ready"] and status["dividends"] == record["dividends"])
        stage.require(status["volumes"] == self.request["volumes"])
        if record["admission"] is not None:
            previous_expiry = min(
                stage.offset_datetime(issue["expires_at"])
                for issue in record["admission"]["issues"].values()
            )
            if status["admission"] is not None:
                stage.require(stage.same_inputs(status["admission"], record["admission"]))
            else:
                stage.require(previous_expiry <= datetime.now(UTC))
        stage.require(self.volumes(record["binding"]) == record["datastores"])
        config_sha = self.activate_recovery(ops, record)
        if "successor_restore" not in record:
            record["successor_restore"] = self.recover(
                self.next_recovery,
                ops,
                self.source,
                record["predecessor_restore"]["restored_epoch"],
            )
            self.record(record)
        validate_restore(stage, record["successor_restore"], self.source, self.next_recovery.name)
        stage.require(self.volumes(record["binding"]) == record["datastores"])
        result = {
            "format": 1,
            "scope": SCOPE,
            "hostname": socket.gethostname(),
            "source": self.source,
            "tree": self.tree,
            "request_sha256": expected,
            "ops_sha256": ops.name,
            "archive_sha256": self.next_recovery.name,
            "runtime": record["runtime"],
            "backup_config_sha256": config_sha,
            "volumes": self.request["volumes"],
            "initial_maintenance_sha256": self.request["initial_maintenance_sha256"],
            "predecessor": record["predecessor"],
            "predecessor_restore": record["predecessor_restore"],
            "successor_restore": record["successor_restore"],
        }
        completed = self.directory / "completed.json"
        if completed.exists():
            stage.require(stage.read_record(completed) == result)
        else:
            self.backup.atomic(completed, result)
        self.backup.atomic(upkeep(stage) / "current.json", result)
        stage.require(active_receipt(stage) == result)
        return result


def update(tested_source, stage, stage_ops, activate_ops):
    stage.require(os.geteuid() == 0 and "BIRJA_BACKUP_LOCK_FD" not in os.environ)
    request = validate_request(
        stage, stage.read_record(stage.INPUTS / "runtime-update.json"), tested_source
    )
    archive, tree, context = stage.verify_hosted(
        stage.ROOT, tested_source, request, receipt_dir=stage.INPUTS / "runtime-ci"
    )
    directory = upkeep(stage) / tested_source
    progress = directory / "transition.json"
    prior = stage.RECOVERY / "releases" / request["previous_archive_sha256"]
    stage.verify_recovery(prior, version=10)
    backup = stage.load_module("prior_runtime_backup", prior / "deploy/backup-snapshot.py")
    if progress.exists() or progress.is_symlink():
        with backup.acquire_operation_lock(stage.LOCK) as lock:
            existing = active_receipt(stage)
            if existing is not None and existing["source"] == tested_source:
                stage.require(existing["request_sha256"] == stage.hash_json(request))
                recovery = stage.current_release(stage.RECOVERY, existing["archive_sha256"])
                stage.verify_recovery(recovery, version=10)
                ops = stage.current_release(stage.OPS, existing["ops_sha256"])
                worker = stage.load_module(
                    "current_runtime_worker", recovery / "deploy/backup-snapshot.py"
                )
                config = worker.load_config([])
                stage.require(config["release"] == tested_source)
                stage.require(worker.config_digest(config) == existing["backup_config_sha256"])
                status = stage.serving_evidence(
                    ops,
                    tested_source,
                    existing["runtime"],
                    lock,
                    image_overlay=directory / "images.json",
                    deploy_mode=DEPLOY_MODE,
                    datastore_ops=stage.cutover_datastore_ops(),
                )
                stage.require(status["runtime_ready"] and status["volumes"] == existing["volumes"])
                return existing
            driver = RuntimeUpdate(
                stage, request, archive, tree, context, backup, lock, stage_ops, activate_ops
            )
            return driver.continue_update(stage.read_record(progress))

    def first(_maintenance, status, previous_backup, config, lock):
        stage.require(previous_backup.recovery_binding(config)["bundle_sha256"] == prior.name)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        stage.protected(directory, directory=True, private=True)
        driver = RuntimeUpdate(
            stage, request, archive, tree, context, backup, lock, stage_ops, activate_ops
        )
        stage.require(not progress.exists() and not progress.is_symlink())
        record = driver.prepare(status, config)
        driver.record(record)
        return driver.continue_update(record)

    def check_backup(previous_backup, config, lock):
        verify_preflight_backup(stage, request, previous_backup, config, lock)

    return stage.with_active_stage(first, verify_backup_config=check_backup)
