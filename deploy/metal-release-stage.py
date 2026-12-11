#!/usr/bin/env python3
"""Prepare and promote the reviewed metals release on the selected datastores."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
from pathlib import Path
import os
import re
import shutil
import socket
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
INPUTS = Path("/etc/birja/metal-inputs")
PROFILE = "deploy-recovery-v12"
PROJECT = "birja-prod-metal-candidate"
OPERATION = "metal-0033-cutover"
SYMBOLS = {"XAU", "XAG", "XPT"}
PROVIDER = "worldspotrate"
GUARD_ERRORS = (ValueError, OSError, TypeError, KeyError, IndexError, subprocess.SubprocessError)


def retained_operations():
    # The launcher has verified the full source or retained inventory first.
    path = Path(__file__).with_name("bond-release-stage.py")
    spec = importlib.util.spec_from_file_location("cutover_operations", path)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


ops = retained_operations()


def require(condition):
    if not condition:
        raise ValueError("metal release guard")


def utc(value):
    require(isinstance(value, str))
    result = datetime.fromisoformat(value)
    require(result.utcoffset() == timedelta(0))
    return result


def now():
    return datetime.now(timezone.utc)


def validate_request(value, tested_source, hostname):
    require(isinstance(value, dict) and set(value) == {
        "format", "approved_host", "release", "hosted_run_id", "archive_sha256", "receipt_sha256",
        "previous_archive_sha256", "previous_ops_sha256", "previous_release", "previous_revision",
        "previous_collection_enabled", "prod_env_sha256", "review_sha256", "review_revision",
        "review_digest", "maintenance_start", "maintenance_end", "volumes",
    })
    require(type(value["format"]) is int and value["format"] == 1 and value["approved_host"] == hostname)
    require(ops.hex_id(tested_source, 40) and value["release"] == tested_source)
    require(ops.hex_id(value["previous_release"], 40) and value["previous_release"] != tested_source)
    # The staged v12 format names v11 / 0031 as its supported predecessor.
    require(value["previous_revision"] == "0031" and value["previous_collection_enabled"] is False)
    require(type(value["hosted_run_id"]) is int and value["hosted_run_id"] > 0)
    require(type(value["review_revision"]) is int and value["review_revision"] > 0)
    require(all(ops.hex_id(value[key]) for key in (
        "archive_sha256", "receipt_sha256", "previous_archive_sha256", "previous_ops_sha256",
        "prod_env_sha256", "review_sha256", "review_digest",
    )))
    require(value["archive_sha256"] != value["previous_archive_sha256"])
    start, end = (utc(value[key]) for key in ("maintenance_start", "maintenance_end"))
    opening = start.replace(hour=0, minute=15, second=0, microsecond=0)
    closing = start.replace(hour=4, minute=0, second=0, microsecond=0)
    require(opening <= start < end <= closing)
    volumes = value["volumes"]
    require(isinstance(volumes, dict) and volumes.keys() == ops.DATASTORES.keys())
    names = set()
    for pair in volumes.values():
        require(isinstance(pair, dict) and pair.keys() == {"original", "candidate"})
        for volume in pair.values():
            require(isinstance(volume, dict) and volume.keys() == {"name", "created_at", "driver", "scope"})
            require(volume["driver"] == volume["scope"] == "local")
            name = volume["name"]
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name))
            require(name not in names and ops.offset_datetime(volume["created_at"]))
            names.add(name)
    return value


def read_request(tested_source):
    require(os.geteuid() == 0 and "BIRJA_BACKUP_LOCK_FD" not in os.environ)
    return validate_request(ops.read_record(INPUTS / "cutover.json"), tested_source, socket.gethostname())


def reviewed_source(request):
    path = ops.protected(INPUTS / "review.json", private=True)
    require(path.stat().st_size <= 8192)
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == request["review_sha256"])
    review = ops.decode(data)
    reviewed_at, valid_until = (utc(review[key]) for key in ("reviewed_at", "valid_until"))
    require(review["source"] == PROVIDER and review["revision"] == request["review_revision"])
    require(review["withdrawn"] is False and review["scopes"].keys() == SYMBOLS)
    checked = now()
    require(reviewed_at <= checked < valid_until and utc(request["maintenance_end"]) < valid_until)
    return data


def verify_hosted(request):
    git = ops.verified_checkout(ROOT, request["release"])
    source = request["release"]
    tree = ops.command([*git, "rev-parse", source + "^{tree}"]).decode().strip()
    context = ops.command([*git, "archive", source, "backend"], timeout=120)
    directory = ops.protected(INPUTS / "ci", directory=True, private=True)
    runner = ops.protected(ROOT / "deploy/tests/run-portfolio-validation.py")
    result = ops.command([
        "/usr/bin/python3", "-I", runner, "--phase", "35", "--suite", "recovery-successor",
        "--verify-successor-receipt", source, "--receipt-dir", directory,
        "--hosted-run-id", str(request["hosted_run_id"]),
    ], timeout=240, env={**ops.ENV, "PYTHONDONTWRITEBYTECODE": "1"})
    require(result.decode().split() == [request["archive_sha256"], request["receipt_sha256"]])
    archive = ops.protected(directory / "recovery.tar.gz", private=True)
    restore = ops.load_module("metal_restore", ROOT / "deploy/verify-restore.py")
    inventory = restore.bundle_verify(archive, request["archive_sha256"], PROFILE)
    require(inventory["source_binding"]["commit"] == source and inventory["source_binding"]["tree"] == tree)
    return archive, tree, hashlib.sha256(context).hexdigest(), restore


def revision(compose, env, lock):
    result = ops.command([*compose, "exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                          "-U", "birja", "-d", "birja", "-c", "SELECT version_num FROM alembic_version;"],
                         env=env, lock=lock)
    value = result.decode().strip()
    require(value in {"0031", "0033"})
    return value


def projected_posture(config, binding, module, *, runtime=None, collection=None):
    posture = ops.verify_effective(config, binding, module, runtime=runtime)
    if collection is not None:
        actual = config["services"]["scheduler"]["environment"].get("METAL_COLLECTION_ENABLED", "false")
        require(actual == ("true" if collection else "false"))
    return posture


def predecessor(request, release, backup, lock, *, require_writers=True):
    ops.verify_ops(release, request["previous_release"])
    _, head, _ = ops.serving_checkout(lock)
    require(head == request["previous_release"])
    live = ops.protected(ops.STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(live) == 4 and live[1] == head)
    module = ops.load_module("metal_predecessor_bindings", release / "deploy/datastore-bindings.py")
    binding = module.read_bindings()
    require(all(binding["volumes"][name]["candidate"] == request["volumes"][name]["original"]
                for name in ops.DATASTORES))
    module.check_running(binding)
    volumes = module.inspect_volumes({"volumes": request["volumes"]})
    compose, env, config = ops.render(release, lock=lock)
    require(revision(compose, env, lock) == request["previous_revision"])
    posture = projected_posture(config, binding, module, collection=False)
    images = {}
    if require_writers:
        for service in ops.WRITERS:
            row = ops.inspect_service(service)
            environment = ops.read_environment(row["Config"]["Env"])
            ops.role_binding(environment, service)
            require(all(environment.get(key) == value for key, value in posture[service].items()))
            require(environment["DATABASE_URL"] == config["services"][service]["environment"]["DATABASE_URL"])
            images[service] = row["Image"]
            require(images[service].startswith("sha256:") and ops.hex_id(images[service][7:]))
    backup_config = backup.load_config([])
    require(backup_config["release"] == head and backup_config["source_project"] == "birja-prod")
    require({str(ops.BINDINGS), str(release / "MANIFEST.json")} <= set(backup_config["recovery_files"]))
    return binding, volumes, posture, images, backup.config_digest(backup_config)


def check_volume_capacity(request, volumes):
    paths = ops.selected_paths(request, volumes)
    required = {}
    for original, candidate in paths.values():
        require(not any(candidate.iterdir()))
        key = candidate.stat().st_dev
        total, _ = required.get(key, (0, candidate))
        required[key] = (total + sum(item.stat().st_size for item in original.rglob("*") if item.is_file()),
                         candidate)
    require(all(shutil.disk_usage(path).free > size for size, path in required.values()))
    return {name: pair["candidate"]["name"] for name, pair in request["volumes"].items()}


def read_predecessor_tools(request):
    previous = ops.RECOVERY / "releases" / request["previous_archive_sha256"]
    ops.verify_recovery(previous, version=10)
    backup = ops.load_module("metal_predecessor_backup", previous / "deploy/backup-snapshot.py")
    return previous, backup


REVIEW_CHECK = """import hashlib, json, sys
from app.db.metal_bootstrap import MetalReviewInput, _review_values
model = MetalReviewInput.model_validate_json(sys.stdin.buffer.read(8193))
encoded = json.dumps(_review_values(model), sort_keys=True, separators=(',', ':'), default=str).encode()
print(hashlib.sha256(encoded).hexdigest())
"""


def probe_predecessor_roles(release, runtime, lock):
    _, _, config = ops.render(release, lock=lock)
    ca = ops.protected(Path("/etc/birja/db-tls/ca.crt"))
    for service, role in ops.ROLES.items():
        environment = config["services"][service]["environment"]
        ops.role_binding(environment, service)
        output = ops.command([
            ops.DOCKER, "run", "--rm", "--pull", "never", "--network", "birja-prod_data",
            "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--mount", f"type=bind,source={ca},target={ops.SSL_CA},readonly", "-i", "--entrypoint",
            "python", runtime, "-c", ops.ROLE_PROBE,
        ], data=ops.encode(environment["DATABASE_URL"]))
        require(ops.decode(output) == [role, True, "0031"])


def prepare_inputs(request, backup, lock, expected_context):
    require(now() < utc(request["maintenance_end"]))
    require(ops.digest(ops.protected(ops.PROD_ENV, private=True)) == request["prod_env_sha256"])
    previous_ops = ops.current_release(ops.OPS, request["previous_ops_sha256"])
    ops.current_release(ops.RECOVERY, request["previous_archive_sha256"])
    prior = predecessor(request, previous_ops, backup, lock)
    selected = check_volume_capacity(request, prior[1])
    raw_review = reviewed_source(request)
    runtime = ops.build_runtime(ROOT, request["release"], expected_context)
    output = ops.command([ops.DOCKER, "run", "--rm", "--pull", "never", "--network", "none",
                          "--read-only", "--cap-drop", "ALL", "-i", "--entrypoint", "python", runtime,
                          "-c", REVIEW_CHECK], data=raw_review)
    require(output.decode().strip() == request["review_digest"])
    probe_predecessor_roles(previous_ops, runtime, lock)
    ops.command(["/bin/bash", previous_ops / "deploy/provision-db-tls.sh", "--production", "--check"],
                env=ops.compose_environment(previous_ops, lock), lock=lock)
    latest = backup.read_state(ops.STATE / "backup", "restore-last-success.json")
    require(latest["ok"] is True and latest["source_release"] == request["previous_release"]
            and latest["source_revision"] == request["previous_revision"]
            and latest["bundle_sha256"] == request["previous_archive_sha256"])
    require(ops.hex_id(latest["snapshot_id"]))
    return runtime, prior, selected, latest["snapshot_id"]


def preflight(tested_source):
    request = read_request(tested_source)
    _, tree, context, _ = verify_hosted(request)
    _, backup = read_predecessor_tools(request)
    with backup.acquire_operation_lock(ops.LOCK) as lock:
        runtime, _, volumes, previous_snapshot = prepare_inputs(request, backup, lock, context)
    return {
        "preparation_ready": True, "release": tested_source, "tree": tree,
        "archive_sha256": request["archive_sha256"], "hosted_run_id": request["hosted_run_id"],
        "runtime_image": runtime, "previous_revision": request["previous_revision"],
        "candidate_volumes": volumes, "previous_snapshot_id": previous_snapshot,
        "review_digest": request["review_digest"], "checked_at": now().isoformat(),
        "maintenance_start": request["maintenance_start"], "maintenance_end": request["maintenance_end"],
    }


def admission(report, request, checked):
    actual = utc(report["checked_at"])
    deadline = utc(report["trade_valid_until"])
    require(timedelta() <= checked - actual <= timedelta(minutes=1) and checked < deadline)
    require(report["schema_revision"] == "0033" and report["ready"] is True
            and report["collection_enabled"] is True and report["collection"]["can_advance"] is True)
    review = report["review"]
    require(review["source"] == PROVIDER and review["revision"] == request["review_revision"]
            and review["digest"] == request["review_digest"] and utc(review["valid_until"]) >= deadline)
    markets = report["markets"]
    require(len(markets) == 3 and {item["symbol"] for item in markets} == SYMBOLS)
    require(all(item["eligible"] is True and utc(item["trade_valid_until"]) >= deadline
                and item["observation_review_revision"] == review["revision"] for item in markets))
    quotes = {item["symbol"]: item["mark"] for item in markets}
    require(all(isinstance(quote, dict) and quote.get("quote_id") for quote in quotes.values()))
    return {"review": review, "quotes": quotes, "trade_valid_until": deadline.isoformat()}


def claim_slot(report, checked):
    opening = checked.replace(hour=0, minute=15, second=0, microsecond=0)
    retry = opening.replace(hour=3, minute=55)
    closing = opening.replace(hour=4, minute=0)
    require(opening <= checked < closing)
    slot = 1 if checked < retry else 2
    collection = report["collection"]
    at = utc(report["checked_at"])
    require(at.date() == checked.date() and at <= checked < at + timedelta(minutes=1))
    require((1 if at < retry else 2) == slot)
    require(collection["current_slot"] == collection["next_slot"] == slot
            and collection["can_advance"] is True and utc(collection["next_slot_at"]) == at)
    return checked.date().isoformat(), slot


def reserve_day(ledger, day, slot, owner):
    require(slot in (1, 2) and ops.hex_id(owner))
    claims = ledger.setdefault(day, {})
    require(str(slot) not in claims)
    require(not claims or (slot == 2 and claims.keys() == {"1"} and claims["1"]["status"] == "failed"))
    claims[str(slot)] = {"owner": owner, "status": "uncertain"}


def resolve_day(ledger, day, slot, owner, outcome):
    claim = ledger[day][str(slot)]
    require(claim == {"owner": owner, "status": "uncertain"} and outcome in {"complete", "failed"})
    claim["status"] = outcome


def collection_outcome(report, day, slot):
    rows = [item for item in report.get("collection", {}).get("slots", [])
            if item["utc_day"] == day and item["slot"] == slot]
    if len(rows) != 1 or rows[0]["state"] not in {"complete", "failed"} or not rows[0]["finished_at"]:
        return None
    row = rows[0]
    if (row["state"] == "complete" and row["results"].keys() == SYMBOLS
            and set(row["results"].values()) <= {"advanced", "already_admitted"}):
        return "complete"
    return "failed"


CANDIDATE_NETWORKS = b"""services:
  backend:
    ports: !reset []
networks:
  app: !override {}
"""

PUBLISH_REVIEW = """import asyncio, pathlib, sys, tempfile
from app.db.metal_bootstrap import _activate
with tempfile.TemporaryDirectory() as root:
    path = pathlib.Path(root) / 'review.json'
    path.write_bytes(sys.stdin.buffer.read(8193))
    asyncio.run(_activate(path))
"""

MIGRATION_ENV = (
    "OTP_HMAC_SECRET=migration-unused-not-an-otp-secret-000000",
    "JWT_SECRET=migration-unused-not-a-jwt-secret-000000",
    "EMAIL_BACKEND=resend", "RESEND_API_KEY=migration-unused", "EMAIL_FROM=migration@example.invalid",
)


class MetalCutover(ops.ProductionCutover):
    """Bind the generic writer boundary to a separate network and the 0033 gate."""

    def __init__(self, request, archive, tree, context, backup, lock, stage_ops, activate_ops, restore):
        self.request, self.archive, self.tree, self.context = request, archive, tree, context
        self.backup, self.lock, self.stage_ops, self.activate_ops = backup, lock, stage_ops, activate_ops
        self.restore = restore
        self.source = request["release"]
        self.original_recovery = ops.RECOVERY / "releases" / request["previous_archive_sha256"]
        self.original_ops = ops.OPS / "releases" / request["previous_ops_sha256"]
        self.state = ops.OPS / "metal-cutover"
        self.owner = ops.hash_json(request)
        self.root = self.state / self.owner
        for path in (self.state, self.root):
            path.mkdir(mode=0o700, exist_ok=True)
            ops.protected(path, directory=True, private=True)
        self.receipt = self.root / "maintenance.json"
        self.new_images = self.root / "images.json"
        self.old_images = self.root / "original-images.json"
        self.volume_overlay = self.root / "candidate-volumes.json"
        self.network_overlay = self.root / "candidate-network.yml"
        self.binding = {"format": 1, "project": "birja-prod", "volumes": request["volumes"]}

    def record(self):
        expected = {"format": 1, "scope": OPERATION, "hostname": self.request["approved_host"],
                    "source": self.source, "tree": self.tree, "request_sha256": self.owner,
                    "archive_sha256": self.request["archive_sha256"]}
        if self.receipt.exists() or self.receipt.is_symlink():
            record = ops.read_record(self.receipt)
            require(all(record.get(key) == value for key, value in expected.items()))
            require(type(record["writes_may_have_started"]) is bool and isinstance(record["steps"], dict))
            return record
        return {**expected, "writes_may_have_started": False, "steps": {}}

    def remaining(self):
        require(utc(self.request["maintenance_start"]) <= now() < utc(self.request["maintenance_end"]))
        return max(1, int((utc(self.request["maintenance_end"]) - now()).total_seconds()))

    def candidate_config(self):
        for path in (self.volume_overlay, self.network_overlay, self.new_images):
            ops.protected(path, private=True)
        require(self.network_overlay.read_bytes() == CANDIDATE_NETWORKS)
        dc = [ops.DOCKER, "compose", "--project-name", PROJECT, "--env-file", ops.PROD_ENV,
              "-f", self.ops / "docker-compose.prod.yml", "-f", self.ops / "deploy/db-security.compose.yml",
              "-f", self.volume_overlay, "-f", self.network_overlay, "-f", self.new_images,
              "--profile", "migrate"]
        env = ops.compose_environment(self.ops, self.lock)
        config = ops.decode(ops.command([*dc, "config", "--format", "json"], env=env, lock=self.lock))
        require(config["name"] == PROJECT and config["networks"]["data"]["internal"] is True)
        require(not config["networks"]["app"].get("ipam") and not config["services"]["backend"].get("ports"))
        require(all(network["name"] == f"{PROJECT}_{name}" and not network.get("external")
                    for name, network in config["networks"].items()))
        module = ops.load_module("metal_candidate_bindings", self.ops / "deploy/datastore-bindings.py")
        posture = projected_posture(config, self.binding, module, runtime=self.runtime, collection=True)
        return dc, env, ops.hash_json(posture)

    def candidate(self, *args, data=None, timeout=120, accepted=(0,)):
        dc, env, _ = self.candidate_config()
        return ops.command([*dc, *args], env=env, lock=self.lock, data=data, timeout=timeout, accepted=accepted)

    def assert_candidate(self):
        self.writers_stopped()
        require(self.candidate("ps", "--status", "running", "--services").decode().splitlines())
        for logical, (service, destination) in ops.DATASTORES.items():
            # Inspect the exact container from the dedicated Compose project.
            container = self.candidate("ps", "-q", service).decode().strip()
            require(re.fullmatch(r"[a-f0-9]{12,64}", container))
            row, = ops.decode(ops.command([ops.DOCKER, "inspect", "--type", "container", container]))
            require(row["Config"]["Labels"]["com.docker.compose.project"] == PROJECT
                    and row["Config"]["Labels"]["com.docker.compose.service"] == service)
            require(row["State"]["Running"] is True and not row["HostConfig"]["Privileged"]
                    and not row["HostConfig"]["PortBindings"])
            mounted, = (mount for mount in row["Mounts"] if mount["Destination"] == destination)
            require(mounted["Name"] == self.binding["volumes"][logical]["candidate"]["name"]
                    and mounted["Type"] == "volume" and mounted["RW"] is True)
        require(set(self.candidate("ps", "--status", "running", "--services").decode().splitlines())
                == {"postgres", "redis"})

    def prepare(self, _record):
        self.runtime, prior, _, _ = prepare_inputs(self.request, self.backup, self.lock, self.context)
        binding, _, posture, old_images, config_sha = prior
        self.ops = self.stage_ops(ROOT, self.source, metal=True)
        manifest = ops.verify_ops(self.ops, self.source)
        require({"deploy/metal-release-stage.py", "deploy/bond-release-stage.py"} <= manifest["files"].keys())
        self.restore.bundle_stage(self.archive, self.request["archive_sha256"], required_profile=PROFILE)
        self.write_images(self.new_images, dict.fromkeys(ops.ROLES, self.runtime))
        self.write_images(self.old_images, old_images)
        module = ops.load_module("metal_prepare_volumes", self.ops / "deploy/datastore-bindings.py")
        self.backup.atomic(self.volume_overlay, module.overlay_value(self.binding))
        fd = os.open(self.network_overlay, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(CANDIDATE_NETWORKS)
        require(self.candidate_config()[2] == ops.hash_json(posture))
        require(not self.candidate("ps", "-a", "-q"))
        ops.command(["/bin/bash", self.ops / "deploy/check-nginx-config.sh"], timeout=30)
        frontend = self.shell_control(self.ops, 'APP_DIR="$1"; build_frontend_release >&2; printf "%s" "$RELEASE_DIR"',
                                      ROOT, timeout=900).decode()
        path = ops.protected(Path(frontend), directory=True)
        return {"ops_sha256": self.ops.name, "runtime": self.runtime, "frontend": frontend,
                "frontend_sha256": ops.hash_json(ops.filesystem_evidence(path)), "original_binding": binding,
                "original_config_sha256": config_sha, "posture_sha256": ops.hash_json(posture)}

    def fence(self, record):
        self.remaining()
        prepared = record["steps"]["prepare"]
        prior = predecessor(self.request, self.original_ops, self.backup, self.lock)
        binding, _, posture, writer_images, config_sha = prior
        require(binding == prepared["original_binding"] and config_sha == prepared["original_config_sha256"])
        require(ops.hash_json(posture) == prepared["posture_sha256"]
                and ops.digest(ops.protected(ops.PROD_ENV, private=True)) == self.request["prod_env_sha256"])
        mounts = self.mounted_datastores(record)
        require(mounts.keys() == ops.DATASTORES.keys() and all(item[2] for item in mounts.values()))
        require(ops.current_release(ops.OPS) == self.original_ops and ops.current_release(ops.RECOVERY) == self.original_recovery)
        epoch = int(now().timestamp())
        record["fence_intent"] = {"stopped_epoch": epoch, "writer_images": writer_images,
                                  "datastore_ids": {name: item[1] for name, item in mounts.items()}}
        self.save(record)
        self.dc(self.original_ops, "stop", *ops.WRITERS, timeout=min(120, self.remaining()))
        self.writers_stopped()
        return {"stopped_epoch": epoch}

    def canonical_original(self, release, *, candidate=False):
        revision_value = self.request["previous_revision"]
        tables = self.backup.identity_tables(revision_value)
        sequences = "\n".join(f"SELECT json_build_array('{name}',last_value,is_called) "
                              f"FROM public.{name}_id_seq;" for name in sorted(tables))
        sql = ("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n"
               + self.backup.schema_guard_sql(revision_value) + self.backup.manifest_sql(revision_value)
               + "\n" + sequences + "\nROLLBACK;\n")
        argv = ("exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "birja", "-d", "birja")
        output = self.candidate(*argv, data=sql.encode()) if candidate else self.dc(release, *argv, data=sql.encode())
        manifest, *rows = [ops.decode(row) for row in output.splitlines()]
        require(manifest["revision"] == revision_value and len(rows) == len(tables))
        manifest["identity_state"] = rows
        self.backup.validate_manifest(manifest)
        return manifest

    def verify_original(self, record):
        self.writers_stopped()
        self.remaining()
        canonical = self.canonical_original(self.original_ops)
        receipt = self.recover_snapshot(self.original_recovery, self.request["previous_release"],
                                        self.request["previous_revision"], record["steps"]["fence"]["stopped_epoch"])
        self.remaining()
        config = self.backup.load_config([])
        require(self.backup.config_digest(config) == record["steps"]["prepare"]["original_config_sha256"])
        raw = self.backup.Job(config).restic("dump", receipt["snapshot_id"], "/manifest.json")
        require(hashlib.sha256(raw).hexdigest() == receipt["manifest_sha256"])
        saved = self.backup.strict_json(raw)
        require(all(saved[key] == value for key, value in canonical.items()))
        require(canonical == self.canonical_original(self.original_ops))
        return receipt | {"canonical_sha256": ops.hash_json(canonical)}

    def copy_original(self, record):
        self.writers_stopped()
        self.remaining()
        expected = record["steps"]["verify_original"]["canonical_sha256"]
        require(ops.hash_json(self.canonical_original(self.original_ops)) == expected)
        module = ops.load_module("metal_copy_bindings", self.original_ops / "deploy/datastore-bindings.py")
        volumes = module.inspect_volumes(self.binding)
        self.dc(self.original_ops, "stop", "postgres", "redis")
        for service, _ in ops.DATASTORES.values():
            ops.inspect_service(service, running=False)
        paths = ops.selected_paths(self.request, volumes)
        record["cold_originals"] = {name: ops.filesystem_evidence(pair[0]) for name, pair in paths.items()}
        self.save(record)
        copied = ops.cold_copy_pair(paths, module.images()["postgres"])
        require(copied == record["cold_originals"] and module.inspect_volumes(self.binding) == volumes)
        self.candidate("up", "-d", "--wait", "--no-build", "postgres", "redis", timeout=min(240, self.remaining()))
        self.assert_candidate()
        require(ops.hash_json(self.canonical_original(self.ops, candidate=True)) == expected)
        return {"canonical_verified": True, "contents": copied, "volumes": self.request["volumes"]}

    def migrate(self, _record):
        self.assert_candidate()
        self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "env", "migrate",
                       *MIGRATION_ENV, "python", "-m", "app.db.portfolio_migrate", timeout=min(200, self.remaining()))
        cmd, env, _ = self.candidate_config()
        require(revision(cmd, env, self.lock) == "0033")
        return {"revision": "0033", "runtime_image": self.runtime}

    def scheduler_status(self, *, candidate=True):
        if candidate:
            raw = self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "scheduler",
                                 "-m", "app.tasks.metal_readiness", "--status", accepted=(0, 1))
        else:
            cmd, env, _ = ops.render(self.ops, image_overlay=self.new_images, lock=self.lock)
            raw = ops.command([*cmd, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "scheduler",
                               "-m", "app.tasks.metal_readiness", "--status"], env=env, lock=self.lock, accepted=(0, 1))
        return ops.decode(raw)

    def admit(self, record):
        self.assert_candidate()
        self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "env", "migrate",
                       *MIGRATION_ENV, "python", "-c", PUBLISH_REVIEW, data=reviewed_source(self.request),
                       timeout=min(40, self.remaining()))
        report = self.scheduler_status()
        require(report["schema_revision"] == "0033" and report["collection_enabled"] is True)
        require(report["review"]["revision"] == self.request["review_revision"]
                and report["review"]["digest"] == self.request["review_digest"])
        day, slot = claim_slot(report, now())
        path = self.state / "collection.json"
        ledger = ops.read_record(path) if path.exists() or path.is_symlink() else {}
        # Retain today's authority independently of the copy and operation receipt.
        ledger = {key: value for key, value in ledger.items() if key >= day}
        reserve_day(ledger, day, slot, self.owner)
        self.backup.atomic(path, ledger)
        record["claim"] = {"source": PROVIDER, "utc_day": day, "slot": slot}
        self.save(record)
        limit = min(45, self.remaining())
        output = self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "scheduler",
                                "-m", "app.tasks.metal_readiness", "--collect-once", "--expected-source", PROVIDER,
                                "--expected-utc-day", day, "--expected-slot", str(slot), timeout=limit, accepted=(0, 1))
        result = ops.decode(output)
        outcome = collection_outcome(result, day, slot)
        if outcome is not None:
            resolve_day(ledger, day, slot, self.owner, outcome)
            self.backup.atomic(path, ledger)
        require(outcome == "complete" and result["claimed_collection_completed"] is True)
        return admission(result, self.request, now())

    def confirm_admission(self, record):
        self.assert_candidate()
        self.remaining()
        value = admission(self.scheduler_status(), self.request, now())
        require(value == record["steps"]["admit"])
        return value

    def restore_context(self, record):
        prepared = record["steps"]["prepare"]
        self.ops = ops.OPS / "releases" / prepared["ops_sha256"]
        self.runtime = prepared["runtime"]
        ops.verify_ops(self.ops, self.source)
        require(ops.read_record(self.new_images) == {"services": {
            name: {"image": self.runtime, "pull_policy": "never"} for name in ops.ROLES}})

    def resume(self, record):
        require({"prepare", "fence", "verify_original", "copy_original", "migrate", "admit"}
                <= record["steps"].keys())
        require(record["writer_admission"] == record["steps"]["admit"])
        self.restore_context(record)
        require(ops.current_release(ops.OPS) in (self.original_ops, self.ops))
        require(ops.current_release(ops.RECOVERY) in (
            self.original_recovery, ops.RECOVERY / "releases" / self.request["archive_sha256"]))

    def switch_source(self, record):
        launcher = ops.APP / "deploy/deploy.sh"
        pending = {"old": self.request["previous_release"], "new": self.source, "tree": self.tree}
        require(record.get("source_handoff") in (None, pending))
        record["source_handoff"] = pending
        self.save(record)
        git, head, present = ops.serving_checkout(self.lock, launcher_may_be_absent=True)
        require(head in (self.request["previous_release"], self.source))
        if not present:
            ops.install_legacy_launcher(launcher)
        if head != self.source:
            ops.command([*git, "fetch", "--no-tags", ROOT, self.source], lock=self.lock, timeout=120)
            require(ops.command([*git, "rev-parse", self.source + "^{tree}"], lock=self.lock).decode().strip() == self.tree)
            self.shell_control(self.ops, 'checkout_source "$1"', self.source)
        git, head, _ = ops.serving_checkout(self.lock)
        require(head == self.source and ops.command([*git, "rev-parse", "HEAD^{tree}"], lock=self.lock).decode().strip() == self.tree)

    def start_writers(self, record):
        require(record["writes_may_have_started"] is True)
        if "opening_intent" not in record:
            # Candidate has no public writers. The sealed result justifies
            # switching its storage into the serving project.
            require(utc(record["writer_admission"]["trade_valid_until"]) > now())
            self.writers_stopped()
        self.candidate("down", "--timeout", "10")
        require(not self.candidate("ps", "-a", "-q"))
        self.select_binding(record, self.binding)
        selected = ops.load_module("metal_serving_volumes", self.ops / "deploy/datastore-bindings.py")
        require(selected.read_bindings() == self.binding)
        if "opening_intent" not in record:
            self.dc(self.ops, "up", "-d", "--wait", "--no-build", "postgres", "redis", images=self.new_images)
        selected.check_running(self.binding)
        command, env, config = ops.render(self.ops, image_overlay=self.new_images, lock=self.lock)
        require(ops.hash_json(projected_posture(config, self.binding, selected, runtime=self.runtime, collection=True))
                == record["steps"]["prepare"]["posture_sha256"])
        require(revision(command, env, self.lock) == "0033")
        if "opening_intent" not in record:
            value = admission(self.scheduler_status(candidate=False), self.request, now())
            require(value == record["writer_admission"])
        else:
            require(record["opening_intent"] == ops.hash_json(record["writer_admission"]))
            # A prior attempt may have opened a writer. Preserve that ledger.
            for service in ops.WRITERS:
                if ops.container_ids(service):
                    writer = ops.inspect_service(service, running=None)
                    if writer["State"]["Running"]:
                        require(writer["Image"] == self.runtime)
        self.switch_source(record)
        self.activate_ops(self.ops)
        # The old catalog cache is independent of the selected persistent data.
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "--no-deps", "catalog-quote-redis",
                images=self.new_images)
        if "opening_intent" not in record:
            require(admission(self.scheduler_status(candidate=False), self.request, now()) == record["writer_admission"])
            record["opening_intent"] = ops.hash_json(record["writer_admission"])
            self.save(record)
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "--no-deps", *ops.WRITERS,
                images=self.new_images, timeout=240)
        frontend = Path(record["steps"]["prepare"]["frontend"])
        require(ops.hash_json(ops.filesystem_evidence(ops.protected(frontend, directory=True)))
                == record["steps"]["prepare"]["frontend_sha256"])
        self.shell_control(self.ops, 'RELEASE_DIR="$1"; swap_current "$RELEASE_DIR"; '
                           'health_check >&2; record metal-0033-cutover', frontend, timeout=120)
        return {"revision": "0033", "writer_image": self.runtime, "started_epoch": int(now().timestamp())}

    def verify_serving(self, record):
        return serving_readback(self.ops, self.binding, record, self.new_images, self.lock)

    def select_recovery(self, record):
        require(record["steps"]["verify_serving"]["runtime_ready"] is True)
        config = ops.read_record(ops.BACKUP_CONFIG)
        old = str(self.original_ops / "MANIFEST.json")
        new = str(self.ops / "MANIFEST.json")
        if config["release"] == self.request["previous_release"]:
            require(config["recovery_files"].count(old) == 1)
            require(self.backup.config_digest(self.backup.load_config([])) ==
                    record["steps"]["prepare"]["original_config_sha256"])
            config["recovery_files"] = [new if path == old else path for path in config["recovery_files"]]
            config["release"] = self.source
            self.backup.atomic(ops.BACKUP_CONFIG, config)
        require(config["release"] == self.source and config["recovery_files"].count(new) == 1
                and config["recovery_files"].count(old) == 0)
        config_sha = self.backup.config_digest(self.backup.load_config([]))
        installed = self.restore.activate_staged(
            self.archive, self.request["archive_sha256"], previous_sha=self.original_recovery.name,
            source_root=ROOT, required_profile=PROFILE, inherited_fd=str(self.lock.fileno()),
            transition={"source_release": self.source, "source_revision": "0033",
                        "serving_ready": True, "writes_may_have_started": True, "backup_config_sha256": config_sha,
                        "volumes": {name: pair["candidate"] for name, pair in self.binding["volumes"].items()}},
        )
        require(ops.current_release(ops.RECOVERY) == installed and ops.current_release(ops.OPS) == self.ops)
        successor = ops.load_module("metal_successor_backup", installed / "deploy/backup-snapshot.py")
        require(successor.recovery_binding(successor.load_config([]), revision="0033")["bundle_sha256"] == installed.name)
        return {"archive_sha256": installed.name, "backup_config_sha256": config_sha,
                "activated_epoch": int(now().timestamp())}

    def recover_original(self, record):
        require(record["writes_may_have_started"] is False)
        if "fence_intent" not in record or record.get("original_reopened") is True:
            return
        self.restore_context(record)
        require(ops.current_release(ops.OPS) == self.original_ops and ops.current_release(ops.RECOVERY) == self.original_recovery)
        self.candidate("down", "--timeout", "10")
        require(not self.candidate("ps", "-a", "-q"))
        old_binding = record["steps"]["prepare"]["original_binding"]
        module = ops.load_module("metal_frozen_bindings", self.original_ops / "deploy/datastore-bindings.py")
        require(module.read_bindings() == old_binding)
        require(ops.read_record(ops.VOLUME_OVERLAY) == module.overlay_value(old_binding))
        require(self.backup.config_digest(self.backup.load_config([])) == record["steps"]["prepare"]["original_config_sha256"])
        volumes = module.inspect_volumes(self.binding)
        mounts = self.mounted_datastores(record)
        if "cold_originals" in record and not record.get("recovery_start_intent"):
            for name, pair in ops.selected_paths(self.request, volumes).items():
                require(ops.filesystem_evidence(pair[0]) == record["cold_originals"][name])
        require(all(name == old_binding["volumes"][logical]["candidate"]["name"]
                    for logical, (name, _, _) in mounts.items()))
        record["recovery_start_intent"] = True
        self.save(record)
        self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "postgres", "redis")
        module.check_running(old_binding)
        verified = record["steps"].get("verify_original")
        if verified is not None and not record.get("original_writers_reopen_pending"):
            require(ops.hash_json(self.canonical_original(self.original_ops)) == verified["canonical_sha256"])
        record["original_writers_reopen_pending"] = True
        self.save(record)
        self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "--no-deps", *ops.WRITERS,
                images=self.old_images)
        predecessor(self.request, self.original_ops, self.backup, self.lock)
        record["original_reopened"] = True
        self.save(record)


def serving_readback(release, binding, record, images, lock):
    ops.verify_ops(release, record["source"])
    _, head, _ = ops.serving_checkout(lock)
    require(head == record["source"] and ops.current_release(ops.OPS) == release)
    live = ops.protected(ops.STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(live) == 4 and live[1] == head and live[3] == OPERATION)
    require(not (ops.STATE / "deploy.pending").exists())
    module = ops.load_module("metal_active_bindings", release / "deploy/datastore-bindings.py")
    require(module.read_bindings() == binding)
    module.inspect_volumes(binding)
    module.check_running(binding)
    runtime = record["steps"]["prepare"]["runtime"]
    compose, env, config = ops.render(release, image_overlay=images, lock=lock)
    require(revision(compose, env, lock) == "0033")
    posture = projected_posture(config, binding, module, runtime=runtime, collection=True)
    require(ops.hash_json(posture) == record["steps"]["prepare"]["posture_sha256"])
    for service in ops.WRITERS:
        writer = ops.inspect_service(service)
        require(writer["Image"] == runtime and writer["State"]["Health"]["Status"] == "healthy")
        settings = config["services"][service]
        require(writer["Config"]["Cmd"] == settings["command"])
        require(set(writer["NetworkSettings"]["Networks"]) == {"birja-prod_app", "birja-prod_data"})
        actual = ops.read_environment(writer["Config"]["Env"])
        require(all(actual.get(key) == value for key, value in settings["environment"].items()))
    scheduler = ops.inspect_service("scheduler")["Id"]
    raw = ops.command([ops.DOCKER, "exec", scheduler, "python", "-m", "app.tasks.metal_readiness", "--status"],
                      accepted=(0, 1))
    report = ops.decode(raw)
    require(report["schema_revision"] == "0033" and report["collection_enabled"] is True)
    return {"runtime_ready": True, "trading_ready": report["ready"], "release": head, "runtime": runtime,
            "archive_sha256": record["archive_sha256"], "metals": report}


def cutover(tested_source, stage_ops, activate_ops):
    request = read_request(tested_source)
    archive, tree, context, restore = verify_hosted(request)
    _, backup = read_predecessor_tools(request)
    with backup.acquire_operation_lock(ops.LOCK) as lock:
        driver = MetalCutover(request, archive, tree, context, backup, lock, stage_ops, activate_ops, restore)
        record = driver.record()
        if "select_recovery" in record["steps"]:
            driver.resume(record)
            driver.verify_serving(record)
        else:
            ops.supervise(driver, record)
        backup.atomic(driver.state / "current.json", {"request": driver.owner,
                                                      "maintenance_sha256": ops.digest(driver.receipt)})
        result = record["steps"]["verify_serving"]
        print(ops.encode({"release": tested_source, "runtime_ready": True,
                          "trading_ready": result["trading_ready"], "archive_sha256": request["archive_sha256"],
                          "maintenance_sha256": ops.digest(driver.receipt)}).decode())
        if not result["trading_ready"]:
            raise SystemExit(1)
