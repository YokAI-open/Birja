#!/usr/bin/env python3
"""Prepare and promote the reviewed metals release on the selected datastores."""

import argparse
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import hashlib
import importlib.util
import json
from pathlib import Path
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
INPUTS = Path("/etc/birja/metal-inputs")
PROFILE = "deploy-recovery-v12"
STOCK_PROFILE = "deploy-recovery-v13"
PROJECT = "birja-prod-metal-candidate"
OPERATION = "metal-0033-cutover"
STOCK_OPERATION = "stock-0034-cutover"
SYMBOLS = {"XAU", "XAG", "XPT"}
PROVIDER = "worldspotrate"
RECOVERY_RESERVE_SECONDS = 240
GUARD_ERRORS = (ValueError, OSError, TypeError, KeyError, IndexError, subprocess.SubprocessError)
INITIAL_REFUSALS = {
    "daily_date_unavailable", "initial_collection_already_used", "initial_collection_incomplete",
    "initial_collection_unavailable", "initial_collection_window_unavailable", "invalid_daily_rows",
    "provider_rate_limited", "request_deadline_passed", "request_timeout", "request_transport_error",
    "review_unavailable", "roster_unavailable", "unexpected_http_status",
}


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


def stock_update(request):
    return request.get("previous_revision") in {"0033", "0034"}


def successor_revision(request):
    return "0034" if stock_update(request) else "0033"


def initial_window(request):
    start, end = (utc(request[key]) for key in ("maintenance_start", "maintenance_end"))
    closing = start.replace(hour=4, minute=0, second=0, microsecond=0)
    if start < closing:
        return None
    require(start < end <= closing.replace(hour=0) + timedelta(days=1))
    return start, end


def predecessor_configuration(current_backup, loaded, *, before, after, release, original_binding):
    """Reconstruct only the two approved successor substitutions."""
    config = dict(loaded)
    if config["release"] == release:
        require(config["recovery_files"].count(after) == 1 and before not in config["recovery_files"])
        config["recovery_files"] = [before if item == after else item for item in config["recovery_files"]]
    else:
        require(config["release"] == original_binding["release"]
                and config["recovery_files"].count(before) == 1 and after not in config["recovery_files"])
    config["release"] = original_binding["release"]
    material = current_backup.config_fingerprint(config)
    require(str(ops.BINDINGS) in material["material"])
    material["material"][str(ops.BINDINGS)] = original_binding["sha256"]
    return current_backup.sha_bytes(json.dumps(material, sort_keys=True).encode())


def restore_private_bytes(path, data):
    """Reinstate the exact protected predecessor bytes before opening its writers."""
    ops.protected(path, private=True)
    fd, temporary = tempfile.mkstemp(prefix=".metal-route-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def validate_request(value, tested_source, hostname, *, stock=False):
    require(isinstance(value, dict) and set(value) == {
        "format", "approved_host", "release", "hosted_run_id", "archive_sha256", "receipt_sha256",
        "previous_archive_sha256", "previous_ops_sha256", "previous_release", "previous_revision",
        "previous_collection_enabled", "prod_env_sha256", "review_sha256", "review_revision",
        "review_digest", "maintenance_start", "maintenance_end", "volumes",
    })
    require(type(value["format"]) is int and value["format"] == 1 and value["approved_host"] == hostname)
    require(ops.hex_id(tested_source, 40) and value["release"] == tested_source)
    require(ops.hex_id(value["previous_release"], 40) and value["previous_release"] != tested_source)
    require(value["previous_revision"] in ({"0033", "0034"} if stock else {"0031"})
            and value["previous_collection_enabled"] is stock)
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
    require(start < end)
    if not stock and initial_window(value) is None:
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


def read_request(tested_source, *, stock=False):
    require(os.geteuid() == 0 and "BIRJA_BACKUP_LOCK_FD" not in os.environ)
    return validate_request(ops.read_record(INPUTS / "cutover.json"), tested_source,
                            socket.gethostname(), stock=stock)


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
    stock = stock_update(request)
    result = ops.command([
        "/usr/bin/python3", "-I", runner, "--phase", "36" if stock else "35", "--suite", "recovery-successor",
        "--verify-successor-receipt", source, "--receipt-dir", directory,
        "--hosted-run-id", str(request["hosted_run_id"]),
    ], timeout=240, env={**ops.ENV, "PYTHONDONTWRITEBYTECODE": "1"})
    require(result.decode().split() == [request["archive_sha256"], request["receipt_sha256"]])
    archive = ops.protected(directory / "recovery.tar.gz", private=True)
    restore = ops.load_module("metal_restore", ROOT / "deploy/verify-restore.py")
    inventory = restore.bundle_verify(archive, request["archive_sha256"], STOCK_PROFILE if stock else PROFILE)
    payload = restore.PORTFOLIO_PAYLOAD_V12 if stock else restore.PORTFOLIO_PAYLOAD_V11
    paths = restore.CORE + restore.UNITS + payload + [restore.SUCCESSOR_COMPOSE]
    require(inventory["source_binding"] == restore.verified_metal_checkout(ROOT, paths)
            and inventory["source_binding"]["commit"] == source)
    return archive, tree, hashlib.sha256(context).hexdigest(), restore


def revision(compose, env, lock):
    result = ops.command([*compose, "exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                          "-U", "birja", "-d", "birja", "-c", "SELECT version_num FROM alembic_version;"],
                         env=env, lock=lock)
    value = result.decode().strip()
    require(value in {"0031", "0033", "0034"})
    return value


def projected_posture(config, binding, module, *, runtime=None, collection=None):
    posture = ops.verify_effective(config, binding, module, runtime=runtime)
    if collection is not None:
        actual = config["services"]["scheduler"]["environment"].get("METAL_COLLECTION_ENABLED", "false")
        require(actual == ("true" if collection else "false"))
    return posture


def require_predecessor_datastores(module, binding):
    # A preceding application-only rollout can leave PostgreSQL mounted to
    # the byte-identical HBA policy from an authenticated retained release.
    for service, image in module.images().items():
        require(ops.inspect_service(service)["Image"] == image)
    module.check_running(binding, before_upgrade=True)


def predecessor(request, release, backup, lock, *, require_writers=True):
    ops.verify_ops(release, request["previous_release"])
    _, head, _ = ops.serving_checkout(lock)
    require(head == request["previous_release"])
    live = ops.protected(ops.STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(live) == 4 and live[1] == head)
    if stock_update(request):
        require(live[3] == (STOCK_OPERATION if request["previous_revision"] == "0034" else OPERATION))
    module = ops.load_module("metal_predecessor_bindings", release / "deploy/datastore-bindings.py")
    binding = module.read_bindings()
    require(all(binding["volumes"][name]["candidate"] == request["volumes"][name]["original"]
                for name in ops.DATASTORES))
    require_predecessor_datastores(module, binding)
    volumes = module.inspect_volumes({"volumes": request["volumes"]})
    compose, env, config = ops.render(release, lock=lock)
    require(revision(compose, env, lock) == request["previous_revision"])
    posture = projected_posture(config, binding, module, collection=request["previous_collection_enabled"])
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
    version = {"0031": 10, "0033": 11, "0034": 12}[request["previous_revision"]]
    ops.verify_recovery(previous, version=version)
    backup = ops.load_module("metal_predecessor_backup", previous / "deploy/backup-snapshot.py")
    return previous, backup


REVIEW_CHECK = """import hashlib, json, sys
from app.db.metal_bootstrap import MetalReviewInput, _review_values
model = MetalReviewInput.model_validate_json(sys.stdin.buffer.read(8193))
encoded = json.dumps(_review_values(model), sort_keys=True, separators=(',', ':'), default=str).encode()
print(hashlib.sha256(encoded).hexdigest())
"""


def probe_predecessor_roles(release, runtime, lock, expected="0031"):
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
        require(ops.decode(output) == [role, True, expected])


def prepare_inputs(request, backup, lock, expected_context):
    require(now() < utc(request["maintenance_end"]))
    window = None if stock_update(request) else initial_window(request)
    path = ops.OPS / "metal-cutover" / "collection.json"
    if window is not None and (path.exists() or path.is_symlink()):
        require(not ops.read_record(path).get(window[0].date().isoformat()))
    require(ops.digest(ops.protected(ops.PROD_ENV, private=True)) == request["prod_env_sha256"])
    previous_ops = ops.current_release(ops.OPS, request["previous_ops_sha256"])
    ops.current_release(ops.RECOVERY, request["previous_archive_sha256"])
    prior = predecessor(request, previous_ops, backup, lock)
    selected = check_volume_capacity(request, prior[1])
    _, _, projected = ops.render(ROOT, lock=lock)
    new_bindings = ops.load_module("metal_proposed_bindings", ROOT / "deploy/datastore-bindings.py")
    require(projected_posture(projected, prior[0], new_bindings, collection=True) == prior[2])
    raw_review = reviewed_source(request)
    runtime = ops.build_runtime(ROOT, request["release"], expected_context)
    output = ops.command([ops.DOCKER, "run", "--rm", "--pull", "never", "--network", "none",
                          "--read-only", "--cap-drop", "ALL", "-i", "--entrypoint", "python", runtime,
                          "-c", REVIEW_CHECK], data=raw_review)
    require(output.decode().strip() == request["review_digest"])
    probe_predecessor_roles(previous_ops, runtime, lock, request["previous_revision"])
    ops.command(["/bin/bash", previous_ops / "deploy/provision-db-tls.sh", "--production", "--check"],
                env=ops.compose_environment(previous_ops, lock), lock=lock)
    latest = backup.read_state(ops.STATE / "backup", "restore-last-success.json")
    require(latest["ok"] is True and latest["source_release"] == request["previous_release"]
            and latest["source_revision"] == request["previous_revision"]
            and latest["bundle_sha256"] == request["previous_archive_sha256"])
    require(ops.hex_id(latest["snapshot_id"]))
    return runtime, prior, selected, latest["snapshot_id"]


def preflight(tested_source, *, stock=False):
    request = read_request(tested_source, stock=stock)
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
    require(report["schema_revision"] == successor_revision(request) and report["ready"] is True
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


def claim_initial_day(report, checked, window):
    start, end = window
    at = utc(report["checked_at"])
    require(start <= at <= checked < min(end, at + timedelta(minutes=1)))
    collection = report["collection"]
    require(report["refusals"] == ["market_unavailable"] and collection["can_advance"] is True
            and collection["current_slot"] is None and not collection["slots"])
    require(all(item["mark"] is None for item in report["markets"]))
    return checked.date().isoformat()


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
    """Bind the writer boundary to isolated candidate volumes and reviewed recovery."""

    target = "0033"
    profile = PROFILE
    operation = OPERATION

    def __init__(self, request, archive, tree, context, backup, lock, stage_ops, activate_ops, restore):
        self.request, self.archive, self.tree, self.context = request, archive, tree, context
        self.backup, self.lock, self.stage_ops, self.activate_ops = backup, lock, stage_ops, activate_ops
        self.restore = restore
        self.source = request["release"]
        self.target = successor_revision(request)
        self.profile = STOCK_PROFILE if stock_update(request) else PROFILE
        self.operation = STOCK_OPERATION if stock_update(request) else OPERATION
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
        self.deadline = time.monotonic() + (utc(request["maintenance_end"]) - now()).total_seconds()
        self.recovery_deadline = None

    def record(self):
        expected = {"format": 1, "scope": self.operation, "hostname": self.request["approved_host"],
                    "source": self.source, "tree": self.tree, "request_sha256": self.owner,
                    "archive_sha256": self.request["archive_sha256"],
                    "hosted_run_id": self.request["hosted_run_id"],
                    "hosted_receipt_sha256": self.request["receipt_sha256"]}
        if self.receipt.exists() or self.receipt.is_symlink():
            record = ops.read_record(self.receipt)
            require(all(record.get(key) == value for key, value in expected.items()))
            require(type(record["writes_may_have_started"]) is bool and isinstance(record["steps"], dict))
            return record
        return {**expected, "writes_may_have_started": False, "steps": {}}

    def remaining(self, *, recovery=False):
        if recovery and self.recovery_deadline is not None:
            remaining = self.recovery_deadline - time.monotonic()
            require(remaining > 0)
            return remaining
        checked = now()
        deadline = utc(self.request["maintenance_end"])
        remaining = min((deadline - checked).total_seconds(), self.deadline - time.monotonic())
        reserve = 0 if recovery else RECOVERY_RESERVE_SECONDS
        require(utc(self.request["maintenance_start"]) <= checked and remaining > reserve)
        return remaining - reserve

    @contextmanager
    def stage_budget(self, name, record):
        if (record["writes_may_have_started"] or name == "prepare"
                or name == "recover_original" and "fence_intent" not in record):
            yield
            return

        def expired(_signal, _frame):
            raise ValueError("approved maintenance deadline expired")

        limit = self.remaining(recovery=name == "recover_original")
        require(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0))
        previous = signal.signal(signal.SIGALRM, expired)
        try:
            signal.setitimer(signal.ITIMER_REAL, limit)
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

    def resume_predecessor(self, record):
        """Reopen the original writer set from a previously interrupted fence."""
        require(record["writes_may_have_started"] is False and "fence_intent" in record)
        require(record["steps"].get("prepare") and record.get("original_reopened") is not True)
        if now() >= utc(self.request["maintenance_end"]) or time.monotonic() >= self.deadline:
            self.recovery_deadline = time.monotonic() + RECOVERY_RESERVE_SECONDS
        try:
            with self.stage_budget("recover_original", record):
                self.recover_original(record)
        finally:
            self.recovery_deadline = None

    def maintenance_command(self, command, *, env, timeout):
        """Stop the owned backup process group, including any inherited lock, at the deadline."""
        self.assert_lock()
        deadline = time.monotonic() + min(timeout, self.remaining())
        with subprocess.Popen([str(arg) for arg in command], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True,
                              pass_fds=(self.lock.fileno(),)) as child:
            try:
                stdout, _ = child.communicate(timeout=deadline - time.monotonic())
            except BaseException:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
                raise
        require(child.returncode == 0)
        self.remaining()
        return stdout

    def candidate_config(self):
        require(ops.digest(ops.protected(ops.PROD_ENV, private=True)) == self.request["prod_env_sha256"])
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
        module = ops.load_module("metal_candidate_live", self.ops / "deploy/datastore-bindings.py")
        selected_images = module.images()
        for logical, (service, destination) in ops.DATASTORES.items():
            # Inspect the exact container from the dedicated Compose project.
            container = self.candidate("ps", "-q", service).decode().strip()
            require(re.fullmatch(r"[a-f0-9]{12,64}", container))
            row, = ops.decode(ops.command([ops.DOCKER, "inspect", "--type", "container", container]))
            require(row["Config"]["Labels"]["com.docker.compose.project"] == PROJECT
                    and row["Config"]["Labels"]["com.docker.compose.service"] == service)
            require(row["Image"] == selected_images[service] and row["State"]["Running"] is True
                    and not row["HostConfig"]["Privileged"]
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
        self.restore.bundle_stage(self.archive, self.request["archive_sha256"], required_profile=self.profile)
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
                                  "datastore_ids": {name: item[1] for name, item in mounts.items()},
                                  "original_routes": {str(path): ops.protected(path, private=True).read_bytes().hex()
                                                      for path in (ops.BINDINGS, ops.VOLUME_OVERLAY)}}
        self.save(record)
        self.dc(self.original_ops, "stop", *ops.WRITERS, timeout=min(120, self.remaining()))
        self.writers_stopped()
        return {"stopped_epoch": epoch}

    def canonical_original(self, release, *, candidate=False, recovery=False):
        revision_value = self.request["previous_revision"]
        tables = self.backup.identity_tables(revision_value)
        sequences = "\n".join(f"SELECT json_build_array('{name}',last_value,is_called) "
                              f"FROM public.{name}_id_seq;" for name in sorted(tables))
        sql = ("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n"
               + self.backup.schema_guard_sql(revision_value) + self.backup.manifest_sql(revision_value)
               + "\n" + sequences + "\nROLLBACK;\n")
        argv = ("exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "birja", "-d", "birja")
        timeout = min(120, self.remaining(recovery=recovery))
        output = (self.candidate(*argv, data=sql.encode(), timeout=timeout) if candidate
                  else self.dc(release, *argv, data=sql.encode(), timeout=timeout))
        manifest, *rows = [ops.decode(row) for row in output.splitlines()]
        require(manifest["revision"] == revision_value and len(rows) == len(tables))
        manifest["identity_state"] = rows
        self.backup.validate_manifest(manifest)
        return manifest

    def recover_snapshot(self, recovery, release, revision, since):
        require(ops.current_release(ops.RECOVERY) == recovery)
        env = ops.compose_environment(self.original_ops, self.lock)
        self.maintenance_command(["/usr/local/sbin/birja-backup"], env=env, timeout=3600)
        backup = self.backup.read_state(ops.STATE / "backup", "last-success.json")
        require(backup["ok"] is True and backup["data_epoch"] >= since and ops.hex_id(backup["snapshot_id"]))
        snapshot = backup["snapshot_id"]
        self.maintenance_command(["/usr/local/sbin/birja-restore-check", "--snapshot", snapshot,
                                  "--approved-clone"], env=env, timeout=3600)
        output = self.maintenance_command(
            ["/usr/bin/python3", "-B", "-I", recovery / "deploy/backup-snapshot.py", "recovery-gate",
             "--snapshot", snapshot, "--source-release", release, "--source-revision", revision,
             "--bundle-sha", recovery.name], env=env, timeout=240,
        )
        require(output.strip() == f"recovery_verified=true id={snapshot}".encode())
        restored = self.backup.read_state(ops.STATE / "backup", "restore-last-success.json")
        require(restored["snapshot_id"] == snapshot)
        return {"snapshot_id": snapshot, "manifest_sha256": restored["manifest_sha256"],
                "dump_sha256": restored["dump_sha256"], "restored_epoch": restored["completed_epoch"]}

    def verify_original(self, record):
        self.writers_stopped()
        self.remaining()
        canonical = self.canonical_original(self.original_ops)
        receipt = self.recover_snapshot(self.original_recovery, self.request["previous_release"],
                                        self.request["previous_revision"], record["steps"]["fence"]["stopped_epoch"])
        self.remaining()
        config = self.backup.load_config([])
        require(self.backup.config_digest(config) == record["steps"]["prepare"]["original_config_sha256"])
        bounded = config | {"timeout_seconds": min(config["timeout_seconds"], self.remaining())}
        raw = self.backup.Job(bounded).restic("dump", receipt["snapshot_id"], "/manifest.json")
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
        self.dc(self.original_ops, "stop", "postgres", "redis", timeout=min(120, self.remaining()))
        for service, _ in ops.DATASTORES.values():
            ops.inspect_service(service, running=False)
        paths = ops.selected_paths(self.request, volumes)
        record["cold_originals"] = {name: self.bounded_evidence(pair[0]) for name, pair in paths.items()}
        self.save(record)
        copied = ops.cold_copy_pair(paths, module.images()["postgres"], copy=self.copy_command,
                                    evidence=self.bounded_evidence)
        require(copied == record["cold_originals"] and module.inspect_volumes(self.binding) == volumes)
        self.candidate("up", "-d", "--wait", "--no-build", "postgres", "redis", timeout=min(240, self.remaining()))
        self.assert_candidate()
        require(ops.hash_json(self.canonical_original(self.ops, candidate=True)) == expected)
        return {"canonical_verified": True, "contents": copied, "volumes": self.request["volumes"]}

    def bounded_evidence(self, path):
        return ops.filesystem_evidence(path, deadline=self.remaining)

    def copy_command(self, command, *, timeout):
        require(command[:2] == [ops.DOCKER, "run"])
        name = f"{PROJECT}-copy-{self.owner[:16]}"
        marker = "org.birja.metal.cutover"
        try:
            return self.maintenance_command(
                [*command[:2], "--name", name, "--label", f"{marker}={self.owner}", *command[2:]],
                env=ops.ENV, timeout=timeout,
            )
        finally:
            inspected = ops.command([ops.DOCKER, "container", "inspect", name], accepted=(0, 1))
            if inspected.strip() not in {b"", b"[]"}:
                row, = ops.decode(inspected)
                require(row["Config"]["Labels"][marker] == self.owner)
                ops.command([ops.DOCKER, "container", "rm", "-f", row["Id"]], timeout=20)

    def migrate(self, _record):
        self.assert_candidate()
        self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "env", "migrate",
                       *MIGRATION_ENV, "python", "-m", "app.db.portfolio_migrate", timeout=min(200, self.remaining()))
        cmd, env, _ = self.candidate_config()
        require(revision(cmd, env, self.lock) == self.target)
        self.configure_candidate_roles()
        return {"revision": self.target, "runtime_image": self.runtime}

    def configure_candidate_roles(self):
        self.assert_candidate()
        psql = ("exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                "-U", "birja", "-d", "birja")
        configure = ops.protected(self.ops / "deploy/configure-db.sh")
        collation = ops.command(["/bin/bash", configure, "--print-collation-preflight"], timeout=10)
        require(self.candidate(*psql, data=collation, timeout=min(15, self.remaining())) == b"collation_ok\n")
        values = {"apply": "true", "bootstrap": "birja", "db_name": "birja"}
        for role in ("app", "scheduler", "migrator"):
            password = ops.protected(Path("/etc/birja") / role, private=True).read_text().strip()
            require(re.fullmatch(r"[a-f0-9]{64}", password))
            values[f"{role}_password"] = password
        prefix = "".join(f"\\set {key} '{value}'\n" for key, value in values.items())
        grants = ops.protected(self.ops / "deploy/db/bootstrap-roles.sql").read_text()
        # The existing bootstrap verifies the incoming authority and exact
        # final grants in one transaction on the fenced candidate.
        self.candidate(*psql, data=(prefix + grants).encode(),
                       timeout=min(150, self.remaining()))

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
        if stock_update(self.request):
            return admission(self.scheduler_status(), self.request, now())
        self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "env", "migrate",
                       *MIGRATION_ENV, "python", "-c", PUBLISH_REVIEW, data=reviewed_source(self.request),
                       timeout=min(40, self.remaining()))
        report = self.scheduler_status()
        require(report["schema_revision"] == "0033" and report["collection_enabled"] is True)
        require(report["review"]["revision"] == self.request["review_revision"]
                and report["review"]["digest"] == self.request["review_digest"])
        window = initial_window(self.request)
        if window is None:
            day, slot = claim_slot(report, now())
            command = ("--collect-once", "--expected-source", PROVIDER,
                       "--expected-utc-day", day, "--expected-slot", str(slot))
        else:
            day, slot = claim_initial_day(report, now(), window), 1
            command = ("--collect-initial", "--maintenance-start", self.request["maintenance_start"],
                       "--maintenance-end", self.request["maintenance_end"])
        path = self.state / "collection.json"
        ledger = ops.read_record(path) if path.exists() or path.is_symlink() else {}
        # Retain today's authority independently of the copy and operation receipt.
        ledger = {key: value for key, value in ledger.items() if key >= day}
        reserve_day(ledger, day, slot, self.owner)
        self.backup.atomic(path, ledger)
        record["claim"] = {"source": PROVIDER, "utc_day": day, "slot": slot}
        if window is not None:
            record["claim"]["initial"] = True
        self.save(record)
        limit = min(45, self.remaining())
        output = self.candidate("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "scheduler",
                                "-m", "app.tasks.metal_readiness", *command, timeout=limit, accepted=(0, 1))
        result = ops.decode(output)
        if window is None:
            outcome = collection_outcome(result, day, slot)
            if outcome is not None:
                resolve_day(ledger, day, slot, self.owner, outcome)
                self.backup.atomic(path, ledger)
            require(outcome == "complete" and result["claimed_collection_completed"] is True)
        elif result.get("initial_collection_completed") is not True:
            reasons = result.get("refusals")
            reason = reasons[0] if isinstance(reasons, list) and len(reasons) == 1 else None
            record["initial_collection_refusal"] = (
                reason if isinstance(reason, str) and reason in INITIAL_REFUSALS else "readiness_unavailable"
            )
            self.save(record)
            raise ValueError("initial metal collection refused")
        else:
            require(not result["collection"]["slots"])
        value = admission(result, self.request, now())
        authored = (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()
        require(all(quote["price_date"] == authored for quote in value["quotes"].values()))
        if window is not None:
            resolve_day(ledger, day, slot, self.owner, "complete")
            self.backup.atomic(path, ledger)
        return value

    def confirm_admission(self, record):
        self.assert_candidate()
        value = admission(self.scheduler_status(), self.request, now())
        require(value == record["steps"]["admit"])

        # Journal recovery before changing either routing file. Keep the
        # predecessor source and operations pointers intact while writers stop.
        self.remaining()
        record["serving_candidate_intent"] = True
        self.save(record)
        self.candidate("down", "--timeout", "10", timeout=min(20, self.remaining()))
        require(not self.candidate("ps", "-a", "-q", timeout=min(30, self.remaining())))
        self.select_binding(record, self.binding)
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "postgres", "redis", images=self.new_images,
                timeout=min(120, self.remaining()))
        self.check_selected_posture(record)
        checked = admission(self.scheduler_status(candidate=False), self.request, now())
        require(checked == value)
        self.remaining()

        # The supervisor persists this intent and its marker together.
        record["opening_intent"] = ops.hash_json(checked)
        return checked

    def check_selected_posture(self, record):
        selected = ops.load_module("metal_serving_volumes", self.ops / "deploy/datastore-bindings.py")
        require(selected.read_bindings() == self.binding)
        selected.check_running(self.binding)
        command, env, config = ops.render(self.ops, image_overlay=self.new_images, lock=self.lock)
        require(ops.hash_json(projected_posture(config, self.binding, selected, runtime=self.runtime, collection=True))
                == record["steps"]["prepare"]["posture_sha256"])
        require(revision(command, env, self.lock) == self.target)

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
        require(record["opening_intent"] == ops.hash_json(record["writer_admission"]))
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
        require(record["opening_intent"] == ops.hash_json(record["writer_admission"]))
        require(not self.candidate("ps", "-a", "-q"))
        self.select_binding(record, self.binding)
        # A host restart may have stopped these stores. Reopen only the
        # selected volumes and verify them before resuming the same ledger.
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "postgres", "redis", images=self.new_images)
        self.check_selected_posture(record)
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
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "--no-deps", *ops.WRITERS,
                images=self.new_images, timeout=240)
        frontend = Path(record["steps"]["prepare"]["frontend"])
        require(ops.hash_json(ops.filesystem_evidence(ops.protected(frontend, directory=True)))
                == record["steps"]["prepare"]["frontend_sha256"])
        self.shell_control(self.ops, 'RELEASE_DIR="$1"; swap_current "$RELEASE_DIR"; '
                           'health_check >&2; record "$2"', frontend, self.operation, timeout=120)
        return {"revision": self.target, "writer_image": self.runtime, "started_epoch": int(now().timestamp())}

    def verify_serving(self, record):
        return serving_readback(self.ops, self.binding, record, self.new_images, self.lock)

    def select_recovery(self, record):
        require(record["steps"]["verify_serving"]["runtime_ready"] is True)
        self.check_selected_posture(record)
        config = ops.read_record(ops.BACKUP_CONFIG)
        old = str(self.original_ops / "MANIFEST.json")
        new = str(self.ops / "MANIFEST.json")
        original_bytes = bytes.fromhex(record["fence_intent"]["original_routes"][str(ops.BINDINGS)])
        require(ops.decode(original_bytes) == record["steps"]["prepare"]["original_binding"])
        original = {"release": self.request["previous_release"],
                    "sha256": hashlib.sha256(original_bytes).hexdigest()}
        require(predecessor_configuration(self.restore.backup_module(), self.backup.load_config([]),
                                          before=old, after=new, release=self.source, original_binding=original)
                == record["steps"]["prepare"]["original_config_sha256"])
        if config["release"] == self.request["previous_release"]:
            require(config["recovery_files"].count(old) == 1)
            config["recovery_files"] = [new if path == old else path for path in config["recovery_files"]]
            config["release"] = self.source
            self.backup.atomic(ops.BACKUP_CONFIG, config)
        require(config["release"] == self.source and config["recovery_files"].count(new) == 1
                and config["recovery_files"].count(old) == 0)
        config_sha = self.backup.config_digest(self.backup.load_config([]))
        installed = self.restore.activate_staged(
            self.archive, self.request["archive_sha256"], previous_sha=self.original_recovery.name,
            source_root=ROOT, required_profile=self.profile, inherited_fd=str(self.lock.fileno()),
            same_stock_schema=self.request["previous_revision"] == "0034",
            transition={"source_release": self.source, "source_revision": self.target,
                        "serving_ready": True, "writes_may_have_started": True, "backup_config_sha256": config_sha,
                        "volumes": {name: pair["candidate"] for name, pair in self.binding["volumes"].items()}},
        )
        require(ops.current_release(ops.RECOVERY) == installed and ops.current_release(ops.OPS) == self.ops)
        successor = ops.load_module("metal_successor_backup", installed / "deploy/backup-snapshot.py")
        require(successor.recovery_binding(successor.load_config([]), revision=self.target)["bundle_sha256"] == installed.name)
        return {"archive_sha256": installed.name, "backup_config_sha256": config_sha,
                "activated_epoch": int(now().timestamp())}

    def recover_original(self, record):
        require(record["writes_may_have_started"] is False)
        if "fence_intent" not in record or record.get("original_reopened") is True:
            return
        self.restore_context(record)
        require(ops.current_release(ops.OPS) == self.original_ops and ops.current_release(ops.RECOVERY) == self.original_recovery)
        def timeout(limit):
            return min(limit, self.remaining(recovery=True))

        self.candidate("down", "--timeout", "10", timeout=timeout(120))
        require(not self.candidate("ps", "-a", "-q", timeout=timeout(30)))
        old_binding = record["steps"]["prepare"]["original_binding"]
        module = ops.load_module("metal_frozen_bindings", self.original_ops / "deploy/datastore-bindings.py")
        reopening = record.get("original_writers_reopen_pending") is True
        if record.get("serving_candidate_intent") is True and not reopening:
            self.writers_stopped()
            mounts = self.mounted_datastores(record)
            for name, (service, _) in ops.DATASTORES.items():
                if name in mounts and mounts[name][0] == self.binding["volumes"][name]["candidate"]["name"]:
                    self.dc(self.ops, "stop", service, timeout=timeout(120))
            self.select_binding(record, old_binding)
            original = record["fence_intent"]["original_routes"]
            for path, value in ((ops.BINDINGS, old_binding), (ops.VOLUME_OVERLAY, module.overlay_value(old_binding))):
                contents = bytes.fromhex(original[str(path)])
                require(ops.decode(contents) == value)
                restore_private_bytes(path, contents)
        require(module.read_bindings() == old_binding)
        require(ops.read_record(ops.VOLUME_OVERLAY) == module.overlay_value(old_binding))
        require(self.backup.config_digest(self.backup.load_config([])) == record["steps"]["prepare"]["original_config_sha256"])
        volumes = module.inspect_volumes(self.binding)
        mounts = self.mounted_datastores(record)
        if "cold_originals" in record and not record.get("recovery_start_intent"):
            for name, pair in ops.selected_paths(self.request, volumes).items():
                require(ops.filesystem_evidence(pair[0], deadline=lambda: self.remaining(recovery=True))
                        == record["cold_originals"][name])
        require(all(name == old_binding["volumes"][logical]["candidate"]["name"]
                    or (record.get("serving_candidate_intent") is True and not reopening and not running)
                    for logical, (name, _, running) in mounts.items()))
        record["recovery_start_intent"] = True
        self.save(record)
        self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "postgres", "redis", timeout=timeout(120))
        module.check_running(old_binding)
        verified = record["steps"].get("verify_original")
        if reopening:
            _, _, posture, _, _ = predecessor(self.request, self.original_ops, self.backup, self.lock,
                                              require_writers=False)
            expected = record["fence_intent"]["writer_images"]
            require(ops.read_record(self.old_images) == {"services": {
                service: {"image": expected[service], "pull_policy": "never"} for service in ops.WRITERS}})
            for service in ops.WRITERS:
                if ops.container_ids(service):
                    row = ops.inspect_service(service, running=None)
                    if row["State"]["Running"]:
                        env = ops.read_environment(row["Config"]["Env"])
                        require(row["Image"] == expected[service]
                                and all(env.get(key) == value for key, value in posture[service].items()))
        elif verified is not None:
            require(ops.hash_json(self.canonical_original(self.original_ops, recovery=True)) == verified["canonical_sha256"])
        record["original_writers_reopen_pending"] = True
        self.save(record)
        self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "--no-deps", *ops.WRITERS,
                images=self.old_images, timeout=timeout(120))
        predecessor(self.request, self.original_ops, self.backup, self.lock)
        record["original_reopened"] = True
        self.save(record)


def serving_readback(release, binding, record, images, lock):
    ops.verify_ops(release, record["source"])
    _, head, _ = ops.serving_checkout(lock)
    require(head == record["source"] and ops.current_release(ops.OPS) == release)
    live = ops.protected(ops.STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(live) == 4 and live[1] == head and live[3] == record["scope"])
    target = "0034" if live[3] == STOCK_OPERATION else "0033"
    require(not (ops.STATE / "deploy.pending").exists())
    module = ops.load_module("metal_active_bindings", release / "deploy/datastore-bindings.py")
    require(module.read_bindings() == binding)
    module.inspect_volumes(binding)
    module.check_running(binding)
    runtime = record["steps"]["prepare"]["runtime"]
    compose, env, config = ops.render(release, image_overlay=images, lock=lock)
    require(revision(compose, env, lock) == target)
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
    require(report["schema_revision"] == target and report["collection_enabled"] is True)
    return {"runtime_ready": True, "trading_ready": report["ready"], "release": head, "runtime": runtime,
            "archive_sha256": record["archive_sha256"], "metals": report}


def cutover(tested_source, stage_ops, activate_ops, *, stock=False):
    request = read_request(tested_source, stock=stock)
    archive, tree, context, restore = verify_hosted(request)
    _, backup = read_predecessor_tools(request)
    with backup.acquire_operation_lock(ops.LOCK) as lock:
        driver = MetalCutover(request, archive, tree, context, backup, lock, stage_ops, activate_ops, restore)
        record = driver.record()
        if "select_recovery" in record["steps"]:
            driver.resume(record)
            result = driver.verify_serving(record)
        elif record["writes_may_have_started"] is False and "fence_intent" in record:
            driver.resume_predecessor(record)
            print(ops.encode({"predecessor_reopened": True, "cutover_completed": False}).decode())
            raise SystemExit(1)
        else:
            ops.supervise(driver, record, budget=driver.stage_budget)
            result = record["steps"]["verify_serving"]
        backup.atomic(driver.state / "current.json", {"request": driver.owner,
                                                      "maintenance_sha256": ops.digest(driver.receipt)})
        print(ops.encode({"release": tested_source, "runtime_ready": True,
                          "trading_ready": result["trading_ready"], "archive_sha256": request["archive_sha256"],
                          "maintenance_sha256": ops.digest(driver.receipt)}).decode())
        if not result["trading_ready"]:
            raise SystemExit(1)


def active_stage(action):
    require(os.geteuid() == 0 and "BIRJA_BACKUP_LOCK_FD" not in os.environ)
    recovery = ops.current_release(ops.RECOVERY)
    backup = ops.load_module("metal_active_backup", recovery / "deploy/backup-snapshot.py")
    with backup.acquire_operation_lock(ops.LOCK) as lock:
        require(ops.current_release(ops.RECOVERY) == recovery)
        release = ops.current_release(ops.OPS)
        root = ops.OPS / "metal-cutover"
        active = ops.read_record(root / "current.json")
        require(active.keys() == {"request", "maintenance_sha256"}
                and all(ops.hex_id(value) for value in active.values()))
        directory = root / active["request"]
        file = ops.protected(directory / "maintenance.json", private=True)
        require(ops.digest(file) == active["maintenance_sha256"])
        record = ops.read_record(file)
        require(record["scope"] in {OPERATION, STOCK_OPERATION} and record["writes_may_have_started"] is True
                and record["hostname"] == socket.gethostname() and record["request_sha256"] == active["request"])
        require(record["steps"]["prepare"]["ops_sha256"] == release.name
                and record["steps"]["select_recovery"]["archive_sha256"] == record["archive_sha256"] == recovery.name)
        config = backup.load_config([])
        target = "0034" if record["scope"] == STOCK_OPERATION else "0033"
        recovery_binding = backup.recovery_binding(config, revision=target)
        require(recovery_binding["bundle_sha256"] == recovery.name and config["release"] == record["source"]
                and str(release / "MANIFEST.json") in config["recovery_files"]
                and recovery_binding["config_sha256"] == record["steps"]["select_recovery"]["backup_config_sha256"])
        require(record["steps"]["copy_original"]["canonical_verified"] is True)
        binding = {"format": 1, "project": "birja-prod", "volumes": record["steps"]["copy_original"]["volumes"]}
        report = serving_readback(release, binding, record, directory / "images.json", lock)
        return action(record, report, backup, config, lock, file, recovery_binding)


def status(command="--metal-status"):
    def checked(_record, report, _backup, _config, lock, _file, _binding):
        if command == "--metal-status":
            return report, report["trading_ready"] is True
        service, module, args = {
            "--bond-status": ("backend", "app.tasks.bond_release_status", ("check-admitted",)),
            "--dividend-status": ("scheduler", "app.tasks.stock_dividend_activation", ("--check",)),
        }[command]
        container = ops.inspect_service(service)["Id"]
        raw = ops.command([ops.DOCKER, "exec", container, "python", "-m", module, *args], lock=lock, accepted=(0, 1))
        result = ops.decode(raw)
        return result, result["status"] in ({"ready", "disabled"} if command == "--dividend-status" else {"ready"})

    report, ready = active_stage(checked)
    print(ops.encode(report).decode())
    if not ready:
        raise SystemExit(1)


def verify_maintenance(file):
    def checked(record, report, _backup, _config, _lock, active_file, _binding):
        target = report["metals"]["schema_revision"]
        require(file == active_file and record["steps"]["migrate"]["revision"] == target)
        require(record["opening_intent"] == ops.hash_json(record["writer_admission"]))
        require(record["writer_admission"] == record["steps"]["admit"])
        require(record["steps"]["verify_serving"]["runtime_ready"] is True
                and record["steps"]["verify_serving"]["runtime"] == report["runtime"])
        require(all(ops.hex_id(record["steps"]["verify_original"][key]) for key in (
            "snapshot_id", "manifest_sha256", "dump_sha256", "canonical_sha256")))
        return {"runtime_ready": True, "trading_ready": report["trading_ready"], "release": record["source"],
                "revision": target, "archive_sha256": record["archive_sha256"],
                "maintenance_sha256": ops.digest(file)}

    report = active_stage(checked)
    print(ops.encode(report).decode())
    if not report["trading_ready"]:
        raise SystemExit(1)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value))
    return ops.identifier(int(value))


def position_state(value):
    require(value.keys() == {"cash", "quantities", "trade_count"})
    require(value["quantities"].keys() == SYMBOLS and type(value["trade_count"]) is int and value["trade_count"] >= 0)
    result = {symbol: ops.decimal_value(quantity) for symbol, quantity in value["quantities"].items()}
    require(all(quantity >= 0 and quantity == quantity.quantize(Decimal("0.001")) for quantity in result.values()))
    cash = ops.money_value(value["cash"])
    require(cash >= 0)
    return cash, result, value["trade_count"]


def validate_fills(value):
    portfolio = identifier(value["portfolio_id"])
    identifier(value["user_id"])
    cash, quantities, count = position_state(value["before"])
    require(len(value["fills"]) == 6)
    trades, keys, sides = [], set(), set()
    last_at = None
    for item in value["fills"]:
        require(item.keys() == {"receipt", "replay", "history"})
        receipt, history = item["receipt"], item["history"]
        require(receipt == item["replay"] and identifier(receipt["portfolio_id"]) == portfolio)
        trade = identifier(receipt["trade_id"])
        key = receipt["idempotency_key"]
        require(isinstance(key, str) and str(UUID(key)) == key and key not in keys)
        keys.add(key)
        symbol, side = receipt["symbol"], receipt["side"]
        require(symbol in SYMBOLS and side in {"buy", "sell"} and (symbol, side) not in sides)
        if side == "sell":
            require((symbol, "buy") in sides)
        sides.add((symbol, side))
        mark = receipt["mark"]
        identifier(mark["quote_id"])
        require((mark["source"], mark["mode"], mark["basis"]) == (PROVIDER, "daily_reference", "utc_daily_composite_close"))
        day = utc(mark["observed_at"])
        publish = utc(mark["published_at"])
        executed = utc(receipt["executed_at"])
        require(day.time() == datetime.min.time() and day.date().isoformat() == mark["price_date"])
        require(publish.date() == (day + timedelta(days=1)).date() and publish <= executed < day + timedelta(hours=52))
        require(last_at is None or executed >= last_at)
        last_at = executed
        price = ops.decimal_value(mark["price"])
        units = ops.decimal_value(receipt["quantity"])
        require(price > 0 and units == Decimal("0.001"))
        with localcontext(prec=50):
            amount = (price * units).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        require(amount > 0)
        before = quantities[symbol]
        delta = -amount if side == "buy" else amount
        after = before + (units if side == "buy" else -units)
        require(cash == ops.money_value(receipt["cash_before"]) and delta == ops.money_value(receipt["cash_delta"])
                and cash + delta == ops.money_value(receipt["cash_after"]) and cash + delta >= 0)
        require(before == ops.decimal_value(receipt["quantity_before"])
                and after == ops.decimal_value(receipt["quantity_after"]) and after >= 0)
        require(history["kind"] == "metal_trade" and history["asset_type"] == "metal"
                and history["id"] == f"metal_trade:{trade}")
        require(all(history[field] == receipt[field] for field in ("symbol", "name", "side", "mark")))
        require(ops.decimal_value(history["quantity"]) == units and ops.money_value(history["cash_delta"]) == delta)
        require(utc(history["recorded_at"]) == utc(history["filled_at"]) == executed)
        require(not trades or trade > trades[-1])
        trades.append(trade)
        cash += delta
        quantities[symbol] = after
    require((cash, quantities, count + len(trades)) == position_state(value["after"]))
    require(quantities == position_state(value["before"])[1])
    return trades


def reconcile_database(value, trades, lock):
    portfolio, user = identifier(value["portfolio_id"]), identifier(value["user_id"])
    ids = ",".join(str(item) for item in trades)
    query = """BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT to_jsonb(e) FROM (
 SELECT t.id AS trade_id, t.idempotency_key::text, t.side, c.symbol, t.quantity::text,
        m.price::text, m.id::text AS quote_id, m.source, m.price_date::text, m.observed_at::text,
        m.published_at::text, t.cash_delta::text, f.cash_before::text, f.cash_after::text,
        f.quantity_before::text, f.quantity_after::text, f.executed_at::text, m.review_revision, m.basis
 FROM public.trades t JOIN public.metal_fill_facts f ON f.trade_id = t.id
 JOIN public.metal_observations m ON m.id = f.observation_id AND m.coin_id = t.coin_id
 JOIN public.coins c ON c.id = t.coin_id
 JOIN public.accounts a ON a.id = t.portfolio_id AND a.user_id = t.user_id
 WHERE a.id = :'portfolio'::bigint AND a.user_id = :'owner'::bigint AND a.closed_at IS NULL
 AND t.id = ANY(string_to_array(:'trades', ',')::bigint[])
) AS e ORDER BY trade_id;
SELECT json_build_object('cash', cash::text, 'trade_count',
        (SELECT count(*) FROM public.trades WHERE portfolio_id = :'portfolio'::bigint AND user_id = :'owner'::bigint))
FROM public.accounts WHERE id = :'portfolio'::bigint AND user_id = :'owner'::bigint AND closed_at IS NULL;
SELECT json_build_object('symbol', c.symbol, 'quantity', h.quantity::text)
FROM public.holdings h JOIN public.coins c ON c.id = h.coin_id
WHERE portfolio_id = :'portfolio'::bigint AND user_id = :'owner'::bigint AND c.asset_class = 'metal';
ROLLBACK;"""
    postgres = ops.inspect_service("postgres")["Id"]
    raw = ops.command([ops.DOCKER, "exec", "-i", postgres, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-v", f"portfolio={portfolio}", "-v", f"owner={user}", "-v", f"trades={ids}",
                       "-U", "birja", "-d", "birja"], lock=lock, data=query.encode())
    rows = [ops.decode(line) for line in raw.splitlines()]
    actual = [row for row in rows if "trade_id" in row]
    require([row["trade_id"] for row in actual] == trades)
    for row, item in zip(actual, value["fills"], strict=True):
        receipt, mark = item["receipt"], item["receipt"]["mark"]
        require(all(row[key] == receipt[key] for key in ("idempotency_key", "side", "symbol")))
        require(all(ops.decimal_value(row[key]) == ops.decimal_value(receipt[key]) for key in (
            "quantity", "cash_delta", "cash_before", "cash_after", "quantity_before", "quantity_after")))
        require(all(row[key] == mark[key] for key in ("quote_id", "source", "price_date", "basis")))
        require(ops.decimal_value(row["price"]) == ops.decimal_value(mark["price"]))
        require(utc(row["executed_at"]) == utc(receipt["executed_at"]))
        require(all(utc(row[key]) == utc(mark[key]) for key in ("observed_at", "published_at")))
        require(type(row["review_revision"]) is int and row["review_revision"] > 0)
    account, = (row for row in rows if "cash" in row)
    holding_rows = [row for row in rows if "symbol" in row and "trade_id" not in row]
    current = dict.fromkeys(SYMBOLS, Decimal())
    for holding in holding_rows:
        require(holding["symbol"] in current)
        current[holding["symbol"]] = ops.decimal_value(holding["quantity"])
    require((ops.money_value(account["cash"]), current, account["trade_count"]) == position_state(value["after"]))


def later_collection(value, lock):
    require(value.keys() == {"utc_day", "slot", "review_revision", "finished_at", "results"})
    day, slot = value["utc_day"], value["slot"]
    require(date.fromisoformat(day).isoformat() == day and type(slot) is int and slot in (1, 2))
    require(type(value["review_revision"]) is int and value["review_revision"] > 0)
    require(value["results"].keys() == SYMBOLS and "advanced" in value["results"].values())
    finished = utc(value["finished_at"])
    require(finished.date().isoformat() == day)
    query = """BEGIN READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT json_build_object('review_revision', review_revision, 'finished_at', finished_at, 'results', results)
FROM public.metal_collection_slots
WHERE utc_day = :'collection_day'::date AND slot = :'collection_slot'::smallint AND state = 'complete';
ROLLBACK;"""
    postgres = ops.inspect_service("postgres")["Id"]
    row, = [ops.decode(line) for line in ops.command(
        [ops.DOCKER, "exec", "-i", postgres, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
         "-v", f"collection_day={day}", "-v", f"collection_slot={slot}", "-U", "birja", "-d", "birja"],
        data=query.encode(), lock=lock,
    ).splitlines()]
    require(row["review_revision"] == value["review_revision"] and row["results"] == value["results"]
            and utc(row["finished_at"]) == finished)
    return finished


def verify_serving(file, stage):
    value = ops.read_record(file, limit=65536)

    def checked(record, report, backup, config, lock, active_file, binding):
        require(value.keys() == {"format", "release", "archive_sha256", "maintenance_sha256", "hosted_run_id",
                                "hosted_receipt_sha256", "user_id", "portfolio_id", "before", "after", "fills",
                                "later_collection", "snapshot_id"})
        require(type(value["format"]) is int and value["format"] == 1)
        require(value["release"] == record["source"] and value["archive_sha256"] == record["archive_sha256"]
                and value["maintenance_sha256"] == ops.digest(active_file))
        require(value["hosted_run_id"] == record["hosted_run_id"]
                and value["hosted_receipt_sha256"] == record["hosted_receipt_sha256"])
        trades = validate_fills(value)
        first = utc(value["fills"][0]["receipt"]["executed_at"])
        last = utc(value["fills"][-1]["receipt"]["executed_at"])
        require(first.timestamp() >= record["steps"]["start_writers"]["started_epoch"] and last <= now())
        reconcile_database(value, trades, lock)
        if stage == "complete":
            later = later_collection(value["later_collection"], lock)
            require(later.date() > last.date() and later <= now())
            snapshot = value["snapshot_id"]
            require(ops.hex_id(snapshot))
            state = ops.STATE / "backup"
            latest = backup.read_state(state, "last-success.json")
            require(latest["snapshot_id"] == snapshot and latest["data_epoch"] > later.timestamp())
            require(latest["data_epoch"] > last.timestamp())
            expected = binding | {"source_release": value["release"],
                                  "source_revision": report["metals"]["schema_revision"]}
            ops.command(["/usr/bin/python3", "-B", "-I", Path(backup.__file__), "recovery-gate", "--snapshot", snapshot,
                         "--source-release", expected["source_release"], "--source-revision", expected["source_revision"],
                         "--bundle-sha", expected["bundle_sha256"]], lock=lock,
                        env={**ops.ENV, "BIRJA_BACKUP_LOCK_FD": str(lock.fileno())}, timeout=240)
            restored = backup.read_state(state, "restore-last-success.json")
            require(restored["snapshot_id"] == snapshot and all(restored[key] == item for key, item in expected.items()))
        else:
            require(value["later_collection"] is None and value["snapshot_id"] is None)
        return {"verified": True, "stage": stage, "release": record["source"], "fills": len(trades),
                "evidence_sha256": ops.digest(file)}

    print(ops.encode(active_stage(checked)).decode())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--metal-preflight", action="store_true")
    commands.add_argument("--stock-preflight", action="store_true")
    commands.add_argument("--metal-status", action="store_true")
    commands.add_argument("--verify-maintenance-receipt", type=Path)
    commands.add_argument("--verify-serving-receipt", type=Path)
    parser.add_argument("--tested-source")
    parser.add_argument("--stage", choices=("fills", "complete"))
    args = parser.parse_args(argv)
    try:
        require((args.tested_source is not None) == (args.metal_preflight or args.stock_preflight))
        require((args.stage is not None) == (args.verify_serving_receipt is not None))
        if args.metal_preflight or args.stock_preflight:
            print(ops.encode(preflight(args.tested_source, stock=args.stock_preflight)).decode())
        elif args.metal_status:
            status()
        elif args.verify_maintenance_receipt is not None:
            verify_maintenance(args.verify_maintenance_receipt)
        else:
            verify_serving(args.verify_serving_receipt, args.stage)
    except GUARD_ERRORS:
        print("metal_release_refused=true diagnostics=redacted", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
