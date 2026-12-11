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
