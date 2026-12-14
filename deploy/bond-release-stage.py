#!/usr/bin/env python3
"""Verify and promote the reviewed 0031 release on the selected datastores."""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
INPUTS = Path("/etc/birja/bond-inputs")
OPS = Path("/var/lib/birja/ops")
RECOVERY = Path("/var/lib/birja/recovery")
APP = Path("/srv/birja")
LOCK = Path("/var/lock/birja-deploy.lock")
STATE = Path("/var/lib/birja")
PROD_ENV = Path("/etc/birja/prod.env")
BINDINGS = Path("/etc/birja/datastore-bindings.json")
VOLUME_OVERLAY = OPS / "datastore-volumes.json"
BACKUP_CONFIG = Path("/etc/birja/backup.env")
DOCKER = "/usr/bin/docker"
ENV = {"PATH": "/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LANG": "C.UTF-8"}
ORIGINAL_SOURCE = "c558d7d4deb2e13d005013033c6ae74d3ddffe4e"
LEGACY_LAUNCHER = b'#!/bin/bash\nexec /usr/local/sbin/birja-deploy "$@"\n'
COHORTS = {
    "treasury": "us-treasury-note-2029-10-15-4875",
    "corporate": "northern-trust-note-2030-11-19-4150",
}
PACKETS = tuple(f"{cohort}-{part}.json" for cohort in COHORTS for part in ("quote", "contract"))
DATASTORES = {"pgdata": ("postgres", "/var/lib/postgresql"), "redisdata": ("redis", "/data")}
WRITERS = ("backend", "scheduler")
ROLES = {"backend": "birja_app", "scheduler": "birja_scheduler", "migrate": "birja_migrator"}
SSL_CA = "/run/birja/db-ca.crt"
POSTURE_FIELDS = (
    "AUTH_ALLOWED_EMAILS_FILE", "PRICE_SOURCE", "STOCK_DATA_ENABLED", "STOCK_ACTIONS_ENABLED",
    "STOCK_DIVIDEND_POSTING_ENABLED", "STOCK_DIVIDEND_LAUNCH_DATE", "PORTFOLIO_DAILY_CAPTURE_ENABLED",
)


def require(condition):
    if not condition:
        raise ValueError("bond release guard")


def hex_id(value, size=64):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{" + str(size) + r"}", value)


def unique_object(items):
    result = {}
    for key, value in items:
        require(key not in result)
        result[key] = value
    return result


def decode(value):
    return json.loads(value, object_pairs_hook=unique_object)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hash_json(value):
    return hashlib.sha256(encode(value)).hexdigest()


def protected(path, *, directory=False, private=False):
    require(path.is_absolute() and path.resolve(strict=True) == path)
    for parent in path.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)
    info = path.lstat()
    require(info.st_uid == 0 and not info.st_mode & (0o077 if private else 0o022))
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
    return path


def read_record(path, limit=1_000_000):
    require(protected(path, private=True).stat().st_size <= limit)
    result = decode(path.read_bytes())
    require(isinstance(result, dict))
    return result


def load_module(name, path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, protected(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_request(value, tested_source, hostname):
    require(isinstance(value, dict) and set(value) == {
        "format", "approved_host", "release", "hosted_run_id", "archive_sha256", "receipt_sha256",
        "previous_archive_sha256", "previous_ops_sha256", "packet_sha256", "volumes",
    })
    require(type(value["format"]) is int and value["format"] == 1)
    require(value["approved_host"] == hostname)
    require(hex_id(tested_source, 40) and value["release"] == tested_source)
    require(type(value["hosted_run_id"]) is int and value["hosted_run_id"] > 0)
    require(all(hex_id(value[key]) for key in
                ("archive_sha256", "receipt_sha256", "previous_archive_sha256", "previous_ops_sha256")))
    require(value["archive_sha256"] != value["previous_archive_sha256"])
    packets = value["packet_sha256"]
    require(isinstance(packets, dict) and set(packets) == set(PACKETS))
    require(all(hex_id(item) for item in packets.values()))
    volumes = value["volumes"]
    require(isinstance(volumes, dict) and set(volumes) == DATASTORES.keys())
    names = set()
    for pair in volumes.values():
        require(isinstance(pair, dict) and set(pair) == {"original", "candidate"})
        for item in pair.values():
            require(isinstance(item, dict) and set(item) == {"name", "created_at", "driver", "scope"})
            require(item["driver"] == item["scope"] == "local")
            name, created_at = item["name"], item["created_at"]
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name))
            require(isinstance(created_at, str) and offset_datetime(created_at))
            require(name not in names)
            names.add(name)
    return value


def offset_datetime(value):
    result = datetime.fromisoformat(value)
    require(result.utcoffset() is not None)
    return result


def command(args, *, env=None, data=None, timeout=60, lock=None, accepted=(0,)):
    result = subprocess.run(
        [str(arg) for arg in args], input=data, capture_output=True, check=False,
        env=ENV if env is None else env, timeout=timeout,
        pass_fds=(lock.fileno(),) if lock is not None else (),
    )
    require(result.returncode in accepted)
    return result.stdout


def current_release(base, expected=None):
    protected(base, directory=True, private=True)
    pointer = base / "current"
    info = pointer.lstat()
    require(stat.S_ISLNK(info.st_mode) and info.st_uid == 0)
    target = pointer.readlink()
    require(target == base / "releases" / target.name and hex_id(target.name))
    require(expected is None or target.name == expected)
    return protected(target, directory=True, private=True)


def verify_files(root, files):
    require(isinstance(files, dict) and 0 < len(files) <= 5000)
    for name, sha in files.items():
        value = Path(name)
        require(value.parts and not value.is_absolute() and ".." not in value.parts and hex_id(sha))
        require(digest(protected(root / value)) == sha)


def verify_recovery(path, *, version):
    require(hex_id(path.name) and path.parent == RECOVERY / "releases")
    protected(path, directory=True, private=True)
    inventory = read_record(path / "INVENTORY.json")
    payload = inventory["portfolio_payload"]
    versions = {9: "0029", 10: "0031", 11: "0033", 12: "0034"}
    require(payload["version"] == version and payload["revision"] == versions[version])
    require(inventory["recovery_profile"] == f"deploy-recovery-v{version + 1}")
    checksums = {}
    for line in protected(path / "SHA256SUMS", private=True).read_text().splitlines():
        sha, name = line.split("  ", 1)
        require(name not in checksums)
        checksums[name] = sha
    require(set(checksums) == set(inventory["files"]) | {"INVENTORY.json"})
    verify_files(path, checksums)
    require({str(file.relative_to(path)) for file in path.rglob("*") if file.is_file()}
            == checksums.keys() | {"SHA256SUMS"})
    return inventory


def verify_ops(path, source):
    protected(path, directory=True, private=True)
    manifest = path / "MANIFEST.json"
    record = read_record(manifest)
    require(digest(manifest) == path.name and record["profile"] == "retained-deploy-v1")
    require(record["tested_source"] == source)
    verify_files(path, record["files"])
    require({str(file.relative_to(path)) for file in path.rglob("*") if file.is_file()}
            == record["files"].keys() | {"MANIFEST.json"})
    return record


def verified_checkout(root, tested_source):
    require(os.geteuid() == 0 and hex_id(tested_source, 40))
    protected(root, directory=True, private=True)
    protected(root / ".git", directory=True)
    git = ["/usr/bin/git", "-C", root]
    require(command([*git, "rev-parse", "HEAD", "refs/remotes/origin/main"]).decode().splitlines()
            == [tested_source, tested_source])
    require(not command([*git, "status", "--porcelain", "--untracked-files=all"]))
    return git


def verify_hosted(root, tested_source, request, *, receipt_dir=None):
    git = verified_checkout(root, tested_source)
    context = command([*git, "archive", tested_source, "backend"], timeout=120)
    tree = command([*git, "rev-parse", tested_source + "^{tree}"]).decode().strip()
    context_sha = hashlib.sha256(context).hexdigest()
    path = protected(receipt_dir if receipt_dir is not None else INPUTS / "ci",
                     directory=True, private=True)
    runner = protected(root / "deploy/tests/run-portfolio-validation.py")
    result = command([
        "/usr/bin/python3", "-I", runner, "--phase", "31", "--suite", "recovery-successor",
        "--verify-successor-receipt", tested_source, "--receipt-dir", path,
        "--hosted-run-id", str(request["hosted_run_id"]),
    ], timeout=240, env={**ENV, "PYTHONDONTWRITEBYTECODE": "1"})
    require(result.decode().split() == [request["archive_sha256"], request["receipt_sha256"]])
    archive = protected(path / "recovery.tar.gz", private=True)
    require(digest(archive) == request["archive_sha256"])
    return archive, tree, context_sha


def packet_bytes(request):
    result = {}
    for name in PACKETS:
        path = protected(INPUTS / name, private=True)
        require(path.stat().st_size <= 262144)
        value = path.read_bytes()
        require(hashlib.sha256(value).hexdigest() == request["packet_sha256"][name])
        result[name] = value.decode("utf-8")
    return result


def admission_evidence(report):
    require(report.get("status") == "ready" and isinstance(report["issues"], list))
    require(len(report["issues"]) == 2)
    evidence = {}
    now = datetime.now(timezone.utc)
    checked_at = offset_datetime(report["checked_at"])
    require(checked_at <= now)
    for issue in report["issues"]:
        category = issue["category"]
        require(category in COHORTS and category not in evidence and issue["issue_key"] == COHORTS[category])
        require(issue["status"] == "ready" and issue["reason"] in {"open", "market_closed"})
        require(hex_id(issue["input_digest"]) and hex_id(issue["contract_digest"]))
        expires = offset_datetime(issue["expires_at"])
        require(expires > now)
        next_open = issue["next_open_at"]
        if issue["reason"] == "market_closed":
            next_open = offset_datetime(next_open)
            require(checked_at < next_open < expires)
        else:
            require(next_open is None)
        evidence[category] = {key: issue[key] for key in
                              ("issue_key", "status", "reason", "input_digest", "contract_digest")}
        evidence[category].update(expires_at=expires.astimezone(timezone.utc).isoformat(),
                                  next_open_at=None if next_open is None else next_open.isoformat())
    return {"checked_at": checked_at.isoformat(), "issues": evidence}


def same_inputs(first, second):
    return all(first["issues"][category][key] == second["issues"][category][key] for category in COHORTS
               for key in ("issue_key", "input_digest", "contract_digest", "expires_at"))


PACKET_COMMAND = """import json, pathlib, sys, tempfile
from app.tasks.bond_release_status import main
packets = json.load(sys.stdin)
with tempfile.TemporaryDirectory() as root:
    args = ['check-packets']
    for name, value in packets.items():
        path = pathlib.Path(root) / name
        path.write_text(value)
        args.extend(('--' + name.removesuffix('.json'), str(path)))
    raise SystemExit(main(args))
"""


def check_packets(image, packets):
    output = command([
        DOCKER, "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=8m", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "-i", "--entrypoint", "python",
        image, "-c", PACKET_COMMAND,
    ], data=encode(packets), timeout=30)
    return admission_evidence(decode(output))


def build_runtime(root, source, expected_context):
    git = verified_checkout(root, source)
    data = command([*git, "archive", source, "backend"], timeout=120)
    require(hashlib.sha256(data).hexdigest() == expected_context)
    with tempfile.TemporaryDirectory(prefix="bond-runtime-") as directory:
        path = Path(directory)
        command(["/usr/bin/tar", "-xf", "-", "-C", path], data=data)
        iid_file = path / "image"
        command([DOCKER, "build", "--target", "runtime", "--iidfile", iid_file, path / "backend"],
                timeout=900)
        # BuildKit's iid file and the local engine can expose different OCI
        # objects. Bind the actual local image used by every runtime command.
        identity = command([DOCKER, "image", "inspect", "--format", "{{.Id}}",
                            iid_file.read_text().strip()]).decode().strip()
    require(identity.startswith("sha256:") and hex_id(identity.removeprefix("sha256:")))
    return identity


def container_ids(service):
    require(service in (*WRITERS, "redis", "postgres"))
    values = command([
        DOCKER, "ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=birja-prod",
        "--filter", f"label=com.docker.compose.service={service}",
    ]).decode().splitlines()
    require(len(values) <= 1 and all(hex_id(item) for item in values))
    return values


def inspect_service(service, *, running=True):
    ids = container_ids(service)
    require(len(ids) == 1)
    inspection = decode(command([DOCKER, "inspect", "--type", "container", ids[0]]))
    require(len(inspection) == 1)
    row = inspection[0]
    require(row["Id"] == ids[0] and (running is None or row["State"]["Running"] is running))
    require(not row["HostConfig"]["Privileged"])
    return row


def read_environment(items):
    return unique_object(item.split("=", 1) for item in items)


def role_binding(environment, name):
    require(environment["ENV"] == "prod" and environment["DATABASE_SSL_CA_FILE"] == SSL_CA)
    uri = urlsplit(environment["DATABASE_URL"])
    require((uri.scheme, uri.hostname, uri.port, uri.path, uri.username) ==
            ("postgresql+asyncpg", "postgres", 5432, "/birja", ROLES[name]))
    require(uri.password is not None and re.fullmatch(r"[a-f0-9]{64}", uri.password))
    require(not uri.query and not uri.fragment)
    require(uri.password == protected(Path("/etc/birja") / ROLES[name].split("_", 1)[1],
                                      private=True).read_text().strip())
    return uri.password


def render(ops, overlay=VOLUME_OVERLAY, *, image_overlay=None, lock=None):
    protected(PROD_ENV, private=True)
    protected(overlay, private=True)
    args = [DOCKER, "compose", "--project-name", "birja-prod", "--env-file", PROD_ENV,
            "-f", ops / "docker-compose.prod.yml", "-f", ops / "deploy/db-security.compose.yml",
            "-f", overlay]
    if image_overlay is not None:
        args.extend(["-f", protected(image_overlay, private=True)])
    args.extend(["--profile", "migrate"])
    env = compose_environment(ops, lock)
    config = decode(command([*args, "config", "--format", "json"], env=env, lock=lock))
    require(config["name"] == "birja-prod" and config["networks"]["data"]["internal"] is True)
    return args, env, config


def compose_environment(ops, lock=None):
    env = {**ENV, "BIRJA_APP_DIR": str(APP), "BIRJA_OPS_DIR": str(ops),
           "BIRJA_MIGRATOR_CONTEXT": str(ops / "backend")}
    if lock is not None:
        env["BIRJA_BACKUP_LOCK_FD"] = str(lock.fileno())
    return env


def verify_effective(config, binding, module, *, runtime=None):
    require(config["volumes"] == binding_overlay(binding))
    services = config["services"]
    require(len({role_binding(services[name]["environment"], name) for name in ROLES}) == len(ROLES))
    for service, image in module.images().items():
        require(services[service]["image"] == image == module.inspect_image(image))
        require(not services[service].get("ports") and services[service]["pull_policy"] == "never")
    for name in ROLES:
        if runtime is not None:
            require(services[name]["image"] == runtime and services[name]["pull_policy"] == "never")
        require(any(volume["source"] == "/etc/birja/db-tls/ca.crt" and volume["target"] == SSL_CA
                    and volume["read_only"] is True for volume in services[name]["volumes"]))
    require(services["scheduler"]["environment"]["PRICE_SOURCE"] == "kraken")
    return {name: {key: services[name]["environment"].get(key) for key in POSTURE_FIELDS}
            for name in WRITERS}


def binding_overlay(binding):
    return {name: {"external": True, "name": pair["candidate"]["name"]}
            for name, pair in binding["volumes"].items()}


def serving_checkout(lock=None, *, launcher_may_be_absent=False):
    protected(APP, directory=True)
    protected(APP / ".git/info/sparse-checkout")
    git = ["/usr/bin/git", "-C", APP]
    patterns = command([*git, "sparse-checkout", "list"], lock=lock).decode().splitlines()
    require(patterns == ["/*", "!/deploy/"])
    launcher = APP / "deploy/deploy.sh"
    if launcher.parent.exists() or launcher.parent.is_symlink():
        protected(launcher.parent, directory=True)
    present = launcher.exists() or launcher.is_symlink()
    if present:
        info = protected(launcher).stat()
        require(stat.S_IMODE(info.st_mode) == 0o500 and info.st_size == len(LEGACY_LAUNCHER))
        require(launcher.read_bytes() == LEGACY_LAUNCHER)
    else:
        require(launcher_may_be_absent)
    status = command([*git, "status", "--porcelain=v1", "-z", "--untracked-files=all"], lock=lock)
    require(status in (b"", b" M deploy/deploy.sh\x00" if present else b" D deploy/deploy.sh\x00"))
    head = command([*git, "rev-parse", "--verify", "HEAD^{commit}"], lock=lock).decode().strip()
    return git, head, present


def install_legacy_launcher(launcher):
    require(not launcher.exists() and not launcher.is_symlink())
    launcher.parent.mkdir(mode=0o755, exist_ok=True)
    protected(launcher.parent, directory=True)
    with tempfile.TemporaryDirectory(prefix=".source-handoff-", dir=launcher.parent) as directory:
        pending = Path(directory) / "deploy.sh"
        with pending.open("xb") as stream:
            stream.write(LEGACY_LAUNCHER)
            stream.flush()
            os.fchmod(stream.fileno(), 0o500)
            os.fsync(stream.fileno())
        os.replace(pending, launcher)
    descriptor = os.open(launcher.parent, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def original_serving(request, release):
    verify_ops(release, ORIGINAL_SOURCE)
    _, head, _ = serving_checkout()
    require(head == ORIGINAL_SOURCE)
    live = protected(STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(live) == 4 and live[1] == ORIGINAL_SOURCE)
    module = load_module("original_bindings", release / "deploy/datastore-bindings.py")
    binding = module.read_bindings()
    require(all(binding["volumes"][name]["candidate"] == request["volumes"][name]["original"]
                for name in DATASTORES))
    module.check_running(binding)
    volumes = module.inspect_volumes({"volumes": request["volumes"]})
    _, _, config = render(release)
    posture = verify_effective(config, binding, module)
    writer_images = {}
    for name in WRITERS:
        row = inspect_service(name)
        environment = read_environment(row["Config"]["Env"])
        role_binding(environment, name)
        require(all(environment.get(key) == value for key, value in posture[name].items()))
        require(environment["DATABASE_URL"] == config["services"][name]["environment"]["DATABASE_URL"])
        writer_images[name] = row["Image"]
        require(writer_images[name].startswith("sha256:") and hex_id(writer_images[name][7:]))
    scheduler = inspect_service("scheduler")
    dividend = decode(command([DOCKER, "exec", scheduler["Id"], "python", "-m",
                               "app.tasks.stock_dividend_activation", "--check"]))
    require(dividend["revision"] == "0029" and dividend["status"] in {"ready", "disabled"})
    enabled = posture["scheduler"]["STOCK_DIVIDEND_POSTING_ENABLED"] == "true"
    require(dividend["posting_enabled"] is enabled)
    if enabled:
        require(dividend["configured_date"] == dividend["bound_date"] is not None)
    return binding, volumes, posture, writer_images, dividend


def selected_paths(request, volumes):
    paths = {}
    for logical, pair in request["volumes"].items():
        endpoints = []
        for kind in ("original", "candidate"):
            name = pair[kind]["name"]
            path = Path(volumes[name]["Mountpoint"])
            require(path.name == "_data" and path.parent.name == name)
            protected(path.parent, directory=True)
            require(path.is_dir() and path.resolve(strict=True) == path)
            endpoints.append(path)
        paths[logical] = tuple(endpoints)
    require(len({path for pair in paths.values() for path in pair}) == 4)
    return paths


ROLE_PROBE = """import asyncio, json, sys
from types import SimpleNamespace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.db.connection import database_connect_args

async def check():
    settings = SimpleNamespace(env='prod', database_url=json.load(sys.stdin),
                               database_ssl_ca_file='/run/birja/db-ca.crt')
    engine = create_async_engine(settings.database_url, hide_parameters=True,
                                 connect_args=database_connect_args(settings, migration=True))
    try:
        async with asyncio.timeout(12), engine.begin() as conn:
            await conn.exec_driver_sql('SET TRANSACTION READ ONLY')
            role, verified, revision = (await conn.execute(text('''
                SELECT session_user, current_user = session_user AND EXISTS(
                    SELECT 1 FROM pg_roles WHERE rolname = current_user AND rolcanlogin AND NOT (
                    rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) AND EXISTS(
                    SELECT 1 FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl),
                    (SELECT version_num FROM public.alembic_version)
            '''))).one()
            print(json.dumps([role, verified, revision]))
    finally:
        await engine.dispose()

asyncio.run(check())
"""


def probe_original_roles(ops, runtime):
    _, _, config = render(ops)
    ca = protected(Path("/etc/birja/db-tls/ca.crt"))
    for service, role in ROLES.items():
        environment = config["services"][service]["environment"]
        role_binding(environment, service)
        outcome = command([DOCKER, "run", "--rm", "--pull", "never", "--network", "birja-prod_data",
                           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                           "--mount", f"type=bind,source={ca},target={SSL_CA},readonly", "-i", "--entrypoint",
                           "python", runtime, "-c", ROLE_PROBE], data=encode(environment["DATABASE_URL"]))
        require(decode(outcome) == [role, True, "0029"])


def read_request(tested_source):
    return validate_request(read_record(INPUTS / "cutover.json"), tested_source, socket.gethostname())


def preflight(request):
    require(os.geteuid() == 0)
    previous = current_release(RECOVERY, request["previous_archive_sha256"])
    verify_recovery(previous, version=9)
    old_ops = current_release(OPS, request["previous_ops_sha256"])
    _, volumes, posture, old_images, dividend = original_serving(request, old_ops)
    paths = selected_paths(request, volumes)
    require(all(not any(candidate.iterdir()) for _, candidate in paths.values()))
    old_backup = load_module("original_backup", previous / "deploy/backup-snapshot.py")
    config = old_backup.load_config([])
    require(config["release"] == ORIGINAL_SOURCE and str(BINDINGS) in config["recovery_files"])
    require(str(old_ops / "MANIFEST.json") in config["recovery_files"])
    archive, tree, context_sha = verify_hosted(ROOT, request["release"], request)
    runtime = build_runtime(ROOT, request["release"], context_sha)
    probe_original_roles(old_ops, runtime)
    admission = check_packets(runtime, packet_bytes(request))
    return {"source": request["release"], "tree": tree, "archive_sha256": digest(archive),
            "runtime_image": runtime, "original_images": old_images, "issues": admission["issues"],
            "issues_checked_at": admission["checked_at"],
            "original_posture_sha256": hash_json(posture), "dividend_posting": dividend["posting_enabled"],
            "ready": True}


def supervise(driver, record, *, budget=None):
    """The same writer boundary controls production and the owned rehearsal."""
    def stage(name):
        return nullcontext() if budget is None else budget(name, record)

    def perform(name):
        driver.assert_lock()
        try:
            with stage(name):
                record["steps"][name] = getattr(driver, name)(record)
                driver.assert_lock()
                driver.save(record)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            print(f"bond_cutover_step={name} refused=true diagnostics=redacted", file=sys.stderr)
            raise

    if record["writes_may_have_started"]:
        driver.assert_lock()
        driver.resume(record)
    else:
        try:
            require(not record["steps"])
            for name in ("prepare", "fence", "verify_original", "copy_original", "migrate", "admit"):
                perform(name)
            driver.assert_lock()
            with stage("confirm_admission"):
                record["writer_admission"] = driver.confirm_admission(record)
                record["writes_may_have_started"] = True
                driver.save(record)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            driver.assert_lock()
            if not record["writes_may_have_started"]:
                with stage("recover_original"):
                    driver.recover_original(record)
            raise

    for name in ("start_writers", "verify_serving", "select_recovery"):
        perform(name)


def filesystem_evidence(path, *, deadline=None):
    accumulator = hashlib.sha256()
    count = 0

    def fail(error):
        raise error

    for root, dirs, files in os.walk(path, onerror=fail):
        dirs.sort()
        files.sort()
        for item in (Path(root), *(Path(root) / name for name in files)):
            if deadline is not None:
                deadline()
            info = item.lstat()
            is_file = stat.S_ISREG(info.st_mode)
            require(is_file or stat.S_ISDIR(info.st_mode))
            sha = None
            if is_file and deadline is not None:
                file_hash = hashlib.sha256()
                with item.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        deadline()
                        file_hash.update(chunk)
                sha = file_hash.hexdigest()
            elif is_file:
                sha = digest(item)
            accumulator.update(encode([str(item.relative_to(path)), info.st_mode, info.st_uid,
                                       info.st_gid, sha]))
            count += is_file
        require(all(not (Path(root) / directory).is_symlink() for directory in dirs))
    require(count > 0)
    return {"files": count, "sha256": accumulator.hexdigest()}


def cold_copy_pair(volumes, pinned_copy_image, *, copy=None, evidence=None):
    copy = command if copy is None else copy
    evidence = filesystem_evidence if evidence is None else evidence
    require(set(volumes) == DATASTORES.keys() and pinned_copy_image.startswith("sha256:")
            and hex_id(pinned_copy_image[7:]))
    paths = [path for pair in volumes.values() for path in pair]
    require(len(set(paths)) == 4 and all(path.is_dir() and path.resolve(strict=True) == path
                                       and "," not in str(path) for path in paths))
    require(all(not any(candidate.iterdir()) for _, candidate in volumes.values()))
    result = {}
    for logical, (original, candidate) in sorted(volumes.items()):
        before = evidence(original)
        copy([
            DOCKER, "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
            "--user", "0:0", "--security-opt", "no-new-privileges",
            "--mount", f"type=bind,source={original},target=/original,readonly",
            "--mount", f"type=bind,source={candidate},target=/candidate",
            "--entrypoint", "sh", pinned_copy_image, "-ec", "cp -a /original/. /candidate/",
        ], timeout=900)
        require(before == evidence(original) == evidence(candidate))
        result[logical] = before
    return result


def migration_command(ops, lock):
    record = read_record(OPS / "bond-cutover/maintenance.json")
    require(record["scope"] == "production-bond-0031" and record["hostname"] == socket.gethostname())
    require(record["writes_may_have_started"] is False and "migrate" not in record["steps"])
    request = read_request(record["source"])
    require(record["request_sha256"] == hash_json(request))
    prepared = record["steps"]["prepare"]
    require(ops == OPS / "releases" / prepared["ops_sha256"])
    verify_ops(ops, record["source"])
    require(current_release(RECOVERY, request["previous_archive_sha256"]).is_dir())
    require(current_release(OPS, request["previous_ops_sha256"]).is_dir())
    copy = record["steps"]["copy_original"]
    require(copy["volumes"] == request["volumes"] and copy["canonical_verified"] is True)
    binding = {"format": 1, "project": "birja-prod", "volumes": request["volumes"]}
    module = load_module("migration_bindings", ops / "deploy/datastore-bindings.py")
    require(module.read_bindings() == binding)
    module.inspect_volumes(binding)
    module.check_running(binding)
    args, env, config = render(ops, image_overlay=OPS / "bond-cutover/images.json", lock=lock)
    require(hash_json(verify_effective(config, binding, module, runtime=prepared["runtime"])) ==
            prepared["posture_sha256"])
    revision = command([*args, "exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                        "-U", "birja", "-d", "birja", "-c", "SELECT version_num FROM alembic_version;"],
                       env=env, lock=lock)
    require(revision == b"0029\n")
    return args, env


PUBLISH_COMMAND = """import json, os, pathlib, sys, tempfile
from app.tasks.bond_publish import main
os.environ['BIRJA_BOND_DATABASE_URL'] = os.environ['DATABASE_URL']
with tempfile.TemporaryDirectory() as root:
    for name, value in json.load(sys.stdin).items():
        (pathlib.Path(root) / name).write_text(value)
    for category in ('treasury', 'corporate'):
        quote, terms = (str(pathlib.Path(root) / (category + '-' + part + '.json'))
                        for part in ('quote', 'contract'))
        if main(['publish', quote, '--contract', terms]):
            raise SystemExit(2)
"""


class ProductionCutover:
    def __init__(self, request, archive, tree, context, backup, lock, stage_ops, activate_ops):
        self.request = request
        self.source = request["release"]
        self.archive = archive
        self.tree = tree
        self.context = context
        self.backup = backup
        self.lock = lock
        self.stage_ops = stage_ops
        self.activate_ops = activate_ops
        self.original_recovery = RECOVERY / "releases" / request["previous_archive_sha256"]
        self.original_ops = OPS / "releases" / request["previous_ops_sha256"]
        self.root = OPS / "bond-cutover"
        self.root.mkdir(mode=0o700, exist_ok=True)
        protected(self.root, directory=True, private=True)
        self.receipt = self.root / "maintenance.json"
        self.new_images = self.root / "images.json"
        self.old_images = self.root / "original-images.json"
        self.binding = {"format": 1, "project": "birja-prod", "volumes": request["volumes"]}

    def assert_lock(self):
        with self.backup.acquire_operation_lock(LOCK, str(self.lock.fileno())):
            pass

    def save(self, record):
        self.backup.atomic(self.receipt, record)

    def record(self):
        expected = {"format": 1, "scope": "production-bond-0031", "hostname": socket.gethostname(),
                    "source": self.source, "tree": self.tree, "request_sha256": hash_json(self.request),
                    "archive_sha256": self.request["archive_sha256"]}
        if self.receipt.exists():
            record = read_record(self.receipt)
            require(all(record.get(key) == value for key, value in expected.items()))
            require(type(record["writes_may_have_started"]) is bool and isinstance(record["steps"], dict))
            return record
        require(not self.receipt.is_symlink())
        return {**expected, "writes_may_have_started": False, "steps": {}}

    def shell_control(self, ops, script, *args, timeout=120):
        # Source only the immutable manifest member, retaining the already-held
        # descriptor. These scripts never call the public deploy launcher.
        return command(["/bin/bash", "-euo", "pipefail", "-c",
                        'exec 9<&"$BIRJA_BACKUP_LOCK_FD"; source "$1"; shift; ' + script,
                        "bond-maintenance", ops / "deploy/deploy.sh", *args],
                       env={**compose_environment(ops, self.lock), "BIRJA_RETAINED_DIR": str(ops)},
                       timeout=timeout, lock=self.lock)

    def dc(self, ops, *args, data=None, timeout=120, images=None):
        dc, env, _ = render(ops, image_overlay=images, lock=self.lock)
        return command([*dc, *args], env=env, data=data, timeout=timeout, lock=self.lock)

    def canonical_original(self, ops):
        tables = self.backup.identity_tables("0029")
        sequence = "\n".join(f"SELECT json_build_array('{name}',last_value,is_called) "
                               f"FROM public.{name}_id_seq;" for name in sorted(tables))
        sql = ("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n"
               + self.backup.schema_guard_sql("0029") + self.backup.manifest_sql("0029")
               + "\n" + sequence + "\nROLLBACK;\n")
        rows = self.dc(ops, "exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "birja", "-d", "birja", data=sql.encode(), timeout=120).splitlines()
        require(len(rows) == 1 + len(tables))
        manifest = decode(rows[0])
        require(manifest["revision"] == "0029")
        manifest["identity_state"] = [decode(row) for row in rows[1:]]
        self.backup.validate_manifest(manifest)
        return manifest

    def prepare(self, record):
        require(current_release(RECOVERY) == self.original_recovery)
        require(current_release(OPS) == self.original_ops)
        old_binding, volumes, posture, writer_images, dividend = original_serving(self.request, self.original_ops)
        require(all(not any(candidate.iterdir()) for _, candidate in selected_paths(self.request, volumes).values()))
        original_config = self.backup.load_config([])
        require(original_config["release"] == ORIGINAL_SOURCE and str(BINDINGS) in original_config["recovery_files"])
        require(str(self.original_ops / "MANIFEST.json") in original_config["recovery_files"])
        config_sha = self.backup.config_digest(original_config)
        self.runtime = build_runtime(ROOT, self.source, self.context)
        probe_original_roles(self.original_ops, self.runtime)
        self.packets = packet_bytes(self.request)
        admission = check_packets(self.runtime, self.packets)
        self.ops = self.stage_ops(ROOT, self.source, bond=True)
        verify_ops(self.ops, self.source)
        command(["/bin/bash", self.ops / "deploy/provision-db-tls.sh", "--production", "--check"],
                env=compose_environment(self.ops, self.lock), lock=self.lock, timeout=60)
        self.restore = load_module("successor_restore", ROOT / "deploy/verify-restore.py")
        staged = self.restore.bundle_stage(self.archive, self.request["archive_sha256"])
        verify_recovery(staged, version=10)
        require(current_release(RECOVERY) == self.original_recovery)
        require(current_release(OPS) == self.original_ops)
        self.write_images(self.new_images, dict.fromkeys(ROLES, self.runtime))
        self.write_images(self.old_images, writer_images)
        module = load_module("successor_bindings", self.ops / "deploy/datastore-bindings.py")
        _, _, config = render(self.ops, image_overlay=self.new_images, lock=self.lock)
        require(verify_effective(config, old_binding, module, runtime=self.runtime) == posture)
        command(["/bin/bash", self.ops / "deploy/check-nginx-config.sh"], timeout=30)
        frontend = self.shell_control(
            self.ops, 'APP_DIR="$1"; build_frontend_release >&2; printf "%s" "$RELEASE_DIR"',
            ROOT, timeout=900).decode()
        frontend_sha = hash_json(filesystem_evidence(protected(Path(frontend), directory=True)))
        return {"ops_sha256": self.ops.name, "runtime": self.runtime, "frontend": frontend,
                "frontend_sha256": frontend_sha, "original_config_sha256": config_sha,
                "original_binding": old_binding, "posture_sha256": hash_json(posture),
                "original_dividend": dividend, "packet_admission": admission, "checked_epoch": int(time.time())}

    def write_images(self, path, images):
        self.backup.atomic(path, {"services": {name: {"image": image, "pull_policy": "never"}
                                               for name, image in images.items()}})

    def fence(self, record):
        require(same_inputs(check_packets(self.runtime, self.packets),
                            record["steps"]["prepare"]["packet_admission"]))
        epoch = int(time.time())
        prepared = record["steps"]["prepare"]
        binding, _, posture, writer_images, _ = original_serving(self.request, self.original_ops)
        require(binding == prepared["original_binding"] and hash_json(posture) == prepared["posture_sha256"])
        mounts = self.mounted_datastores(record)
        require(set(mounts) == DATASTORES.keys() and all(
            running and name == binding["volumes"][logical]["candidate"]["name"]
            for logical, (name, _, running) in mounts.items()))
        require(current_release(OPS) == self.original_ops and current_release(RECOVERY) == self.original_recovery)
        record["fence_intent"] = {
            "stopped_epoch": epoch, "writer_images": writer_images,
            "datastore_ids": {logical: container for logical, (_, container, _) in mounts.items()},
            "ops": self.original_ops.name, "recovery": self.original_recovery.name,
        }
        self.save(record)
        self.dc(self.original_ops, "stop", *WRITERS)
        self.writers_stopped()
        return {"stopped_epoch": epoch}

    def writers_stopped(self):
        for name in WRITERS:
            if container_ids(name):
                inspect_service(name, running=False)

    def verify_original(self, record):
        self.writers_stopped()
        canonical = self.canonical_original(self.original_ops)
        frozen = record["steps"]["fence"]["stopped_epoch"]
        receipt = self.recover_snapshot(self.original_recovery, ORIGINAL_SOURCE, "0029", frozen)
        # The recovery gate refreshed inventory under this operation lock.
        self.assert_lock()
        config = self.backup.load_config([])
        require(self.backup.config_digest(config) == record["steps"]["prepare"]["original_config_sha256"])
        raw = self.backup.Job(config).restic("dump", receipt["snapshot_id"], "/manifest.json")
        require(hashlib.sha256(raw).hexdigest() == receipt["manifest_sha256"])
        backup_manifest = self.backup.strict_json(raw)
        require(all(backup_manifest[key] == value for key, value in canonical.items()))
        require(canonical == self.canonical_original(self.original_ops))
        return receipt | {"canonical_sha256": hash_json(canonical)}

    def recover_snapshot(self, recovery, release, revision, since):
        require(current_release(RECOVERY) == recovery)
        env = compose_environment(self.original_ops, self.lock)
        command(["/usr/local/sbin/birja-backup"], env=env, lock=self.lock, timeout=3600)
        result = self.backup.read_state(STATE / "backup", "last-success.json")
        require(result["ok"] is True and result["data_epoch"] >= since)
        snapshot = result["snapshot_id"]
        require(hex_id(snapshot))
        command(["/usr/local/sbin/birja-restore-check", "--snapshot", snapshot, "--approved-clone"],
                env=env, lock=self.lock, timeout=3600)
        output = command(["/usr/bin/python3", "-I", recovery / "deploy/backup-snapshot.py",
                          "recovery-gate", "--snapshot", snapshot, "--source-release", release,
                          "--source-revision", revision, "--bundle-sha", recovery.name],
                         env=env, lock=self.lock, timeout=240)
        require(output.strip() == f"recovery_verified=true id={snapshot}".encode())
        restored = self.backup.read_state(STATE / "backup", "restore-last-success.json")
        require(restored["snapshot_id"] == snapshot)
        return {"snapshot_id": snapshot, "manifest_sha256": restored["manifest_sha256"],
                "dump_sha256": restored["dump_sha256"], "restored_epoch": restored["completed_epoch"]}

    def copy_original(self, record):
        self.writers_stopped()
        require(hash_json(self.canonical_original(self.original_ops)) ==
                record["steps"]["verify_original"]["canonical_sha256"])
        original = load_module("original_bindings", self.original_ops / "deploy/datastore-bindings.py")
        volumes = original.inspect_volumes(self.binding)
        self.dc(self.original_ops, "stop", "postgres", "redis")
        for service, _ in DATASTORES.values():
            inspect_service(service, running=False)
        paths = selected_paths(self.request, volumes)
        record["cold_originals"] = {name: filesystem_evidence(pair[0]) for name, pair in paths.items()}
        self.save(record)
        copy = cold_copy_pair(paths, original.images()["postgres"])
        require(copy == record["cold_originals"])
        require(volumes == original.inspect_volumes(self.binding))
        self.select_binding(record, self.binding)
        successor = load_module("successor_bindings", self.ops / "deploy/datastore-bindings.py")
        successor.check_data(self.binding, volumes)
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "postgres", "redis", images=self.new_images)
        successor.check_running(self.binding)
        require(hash_json(self.canonical_original(self.ops)) ==
                record["steps"]["verify_original"]["canonical_sha256"])
        return {"volumes": self.request["volumes"], "contents": copy, "canonical_verified": True}

    def mounted_datastores(self, record):
        mounts = {}
        original_binding = record["steps"]["prepare"]["original_binding"]
        for logical, (service, destination) in DATASTORES.items():
            if not container_ids(service):
                continue
            row = inspect_service(service, running=None)
            labels = row["Config"]["Labels"]
            require(labels["com.docker.compose.project"] == "birja-prod"
                    and labels["com.docker.compose.service"] == service)
            volume, = (mount for mount in row["Mounts"] if mount["Destination"] == destination)
            approved = (binding["volumes"][logical]["candidate"]["name"]
                        for binding in (original_binding, self.binding))
            require(volume["Type"] == "volume" and volume["RW"] is True and volume["Name"] in approved)
            mounts[logical] = (volume["Name"], row["Id"], row["State"]["Running"])
        return mounts

    def select_binding(self, record, binding):
        self.assert_lock()
        require(binding in (record["steps"]["prepare"]["original_binding"], self.binding))
        self.mounted_datastores(record)
        module = load_module("routing_bindings", self.original_ops / "deploy/datastore-bindings.py")
        overlay = module.overlay_value(binding)
        selection = {"binding": binding, "overlay": overlay}
        if record.get("routing") != selection:
            record["routing"] = selection
            self.save(record)
        for path, value in ((BINDINGS, binding), (VOLUME_OVERLAY, overlay)):
            if read_record(path) != value:
                self.backup.atomic(path, value)
        require(read_record(BINDINGS) == binding and read_record(VOLUME_OVERLAY) == overlay)

    def migrate(self, record):
        self.writers_stopped()
        require(record["steps"]["copy_original"]["canonical_verified"] is True)
        env = compose_environment(self.ops, self.lock)
        command(["/bin/bash", self.ops / "deploy/configure-db.sh", "--production",
                 "--resume-bond-migration", "--approved-operation", "bond-0031-cutover"],
                env=env, lock=self.lock, timeout=300)
        return {"revision": self.revision(), "runtime_image": self.runtime}

    def revision(self):
        revision = self.dc(self.ops, "exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                           "-U", "birja", "-d", "birja", "-c", "SELECT version_num FROM alembic_version;")
        require(revision == b"0031\n")
        return "0031"

    def candidate_readback(self, record):
        require(record["routing"]["binding"] == self.binding)
        self.select_binding(record, self.binding)
        module = load_module("active_bindings", self.ops / "deploy/datastore-bindings.py")
        require(module.read_bindings() == self.binding)
        module.inspect_volumes(self.binding)
        module.check_running(self.binding)
        _, _, config = render(self.ops, image_overlay=self.new_images, lock=self.lock)
        require(hash_json(verify_effective(config, self.binding, module, runtime=self.runtime)) ==
                record["steps"]["prepare"]["posture_sha256"])
        require(self.revision() == "0031")

    def admit(self, record):
        self.writers_stopped()
        self.candidate_readback(record)
        packet_report = check_packets(self.runtime, self.packets)
        self.dc(self.ops, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "migrate",
                "-c", PUBLISH_COMMAND, data=encode(self.packets), images=self.new_images)
        app_report = self.app_admission()
        require(same_inputs(app_report, packet_report))
        scheduler = decode(self.dc(self.ops, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python",
                                   "scheduler", "-m", "app.tasks.bond_release_status", "check-scheduler",
                                   "--prestart", images=self.new_images))
        require(scheduler["revision"] == "0031" and scheduler["status"] == "ready"
                and scheduler["mode"] == "prestart")
        dividend = decode(self.dc(self.ops, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python",
                                  "scheduler", "-m", "app.tasks.stock_dividend_activation", "--check",
                                  images=self.new_images))
        require(dividend == record["steps"]["prepare"]["original_dividend"] | {"revision": "0031"})
        return {"packet_admission": packet_report, "app_admission": app_report,
                "scheduler": scheduler, "verified_epoch": int(time.time())}

    def app_admission(self):
        app = decode(self.dc(self.ops, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python",
                             "backend", "-m", "app.tasks.bond_release_status", "check-admitted",
                             images=self.new_images))
        require(app["revision"] == "0031")
        return admission_evidence(app)

    def confirm_admission(self, record):
        self.writers_stopped()
        self.candidate_readback(record)
        packets = check_packets(self.runtime, self.packets)
        app = self.app_admission()
        require(same_inputs(packets, record["steps"]["admit"]["packet_admission"]) and same_inputs(app, packets))
        now = datetime.now(timezone.utc)
        require(all(offset_datetime(issue["expires_at"]) > now for issue in app["issues"].values()))
        return {"packet": packets, "app": app}

    def resume(self, record):
        steps = record["steps"]
        require({"prepare", "fence", "verify_original", "copy_original", "migrate", "admit"} <= steps.keys())
        writer = record["writer_admission"]
        require(same_inputs(writer["packet"], writer["app"])
                and same_inputs(writer["app"], steps["admit"]["packet_admission"]))
        self.ops = OPS / "releases" / steps["prepare"]["ops_sha256"]
        self.runtime = steps["prepare"]["runtime"]
        verify_ops(self.ops, self.source)
        require(read_record(self.new_images) == {"services": {name: {"image": self.runtime,
                  "pull_policy": "never"} for name in ROLES}})
        staged = RECOVERY / "releases" / self.request["archive_sha256"]
        verify_recovery(staged, version=10)
        require(current_release(RECOVERY) in (self.original_recovery, staged))
        require(current_release(OPS) in (self.original_ops, self.ops))
        self.restore = load_module("successor_restore", ROOT / "deploy/verify-restore.py")
        self.candidate_readback(record)

    def checkout_selected_source(self, record):
        self.assert_lock()
        require(record["writes_may_have_started"] is True)
        require(record["source"] == self.source and record["tree"] == self.tree)
        require(record["steps"]["prepare"]["ops_sha256"] == self.ops.name)
        intent = {"old": ORIGINAL_SOURCE, "new": self.source, "tree": self.tree,
                  "ops": self.ops.name, "launcher_sha256": hashlib.sha256(LEGACY_LAUNCHER).hexdigest()}
        pending = intent | {"completed": False}
        complete = intent | {"completed": True}
        existing = record.get("source_handoff")
        require(existing in (None, pending, complete))
        launcher = APP / "deploy/deploy.sh"
        git, current, present = serving_checkout(self.lock, launcher_may_be_absent=existing == pending)
        require(current in (ORIGINAL_SOURCE, self.source) and (existing != complete or current == self.source))
        if current == self.source and present:
            require(command([*git, "rev-parse", "HEAD^{tree}"], lock=self.lock).decode().strip() == self.tree)
            if existing == pending:
                record["source_handoff"] = complete
                self.save(record)
            return
        if existing is None:
            record["source_handoff"] = pending
            self.save(record)
        try:
            if current == ORIGINAL_SOURCE:
                command([*git, "fetch", "--no-tags", ROOT, self.source], lock=self.lock, timeout=120)
                tree = command([*git, "rev-parse", self.source + "^{tree}"], lock=self.lock).decode().strip()
                require(tree == self.tree)
                if present:
                    launcher.unlink()
                command([*git, "checkout", "--detach", self.source], lock=self.lock, timeout=120)
        finally:
            _, head, present = serving_checkout(self.lock, launcher_may_be_absent=True)
            require(head in (ORIGINAL_SOURCE, self.source))
            if head == self.source:
                require(command([*git, "rev-parse", "HEAD^{tree}"], lock=self.lock).decode().strip() == self.tree)
            if not present:
                install_legacy_launcher(launcher)
            _, restored_head, _ = serving_checkout(self.lock)
            require(restored_head == head)
        require(restored_head == self.source)
        record["source_handoff"] = complete
        self.save(record)

    def start_writers(self, record):
        require(record["writes_may_have_started"] is True)
        self.candidate_readback(record)
        running = set(self.dc(self.ops, "ps", "--status", "running", "--services",
                              images=self.new_images).decode().splitlines()) & set(WRITERS)
        for service in running:
            require(inspect_service(service)["Image"] == self.runtime)
        # After the writer boundary the selected ledger is authoritative.
        # Admission is checked by the serving app for each order.
        self.checkout_selected_source(record)
        self.activate_ops(self.ops)
        self.dc(self.ops, "up", "-d", "--wait", "--no-build", "--no-deps", *WRITERS,
                images=self.new_images, timeout=240)
        frontend = record["steps"]["prepare"]["frontend"]
        require(hash_json(filesystem_evidence(protected(Path(frontend), directory=True))) ==
                record["steps"]["prepare"]["frontend_sha256"])
        self.shell_control(self.ops, 'RELEASE_DIR="$1"; swap_current "$RELEASE_DIR"; '
                           'health_check >&2; record bond-0031-cutover', frontend, timeout=120)
        return {"revision": self.revision(), "writer_image": self.runtime, "started_epoch": int(time.time())}

    def verify_serving(self, record):
        self.candidate_readback(record)
        verified = serving_evidence(self.ops, self.source, self.runtime, self.lock,
                                    expected_admission=record["writer_admission"]["app"])
        require(verified["dividends"] == record["steps"]["prepare"]["original_dividend"] | {"revision": "0031"})
        if verified["trading_ready"] and "serving_admission" not in record:
            record["serving_admission"] = verified["admission"]
        return verified

    def select_recovery(self, record):
        require(record["steps"]["verify_serving"]["runtime_ready"] is True)
        config = read_record(BACKUP_CONFIG)
        original_manifest = str(self.original_ops / "MANIFEST.json")
        successor_manifest = str(self.ops / "MANIFEST.json")
        if config["release"] == ORIGINAL_SOURCE:
            require(config["recovery_files"].count(original_manifest) == 1)
            config["recovery_files"] = [successor_manifest if name == original_manifest else name
                                        for name in config["recovery_files"]]
            config["release"] = self.source
            self.backup.atomic(BACKUP_CONFIG, config)
        require(config["release"] == self.source and config["recovery_files"].count(successor_manifest) == 1)
        self.candidate_readback(record)
        backup_digest = self.backup.config_digest(self.backup.load_config([]))
        release = self.restore.activate_staged(
            self.archive, self.request["archive_sha256"], previous_sha=self.original_recovery.name,
            source_root=ROOT, transition={"source_release": self.source, "source_revision": "0031",
                "serving_ready": True, "writes_may_have_started": True, "backup_config_sha256": backup_digest,
                "volumes": {name: pair["candidate"] for name, pair in self.request["volumes"].items()}},
            inherited_fd=str(self.lock.fileno()),
        )
        require(current_release(RECOVERY) == release and current_release(OPS) == self.ops)
        verify_recovery(self.original_recovery, version=9)
        successor = load_module("successor_backup", release / "deploy/backup-snapshot.py")
        binding = successor.recovery_binding(successor.load_config([]))
        require(binding["bundle_sha256"] == release.name)
        return {"archive_sha256": release.name, "backup_config_sha256": backup_digest,
                "activated_epoch": int(time.time())}

    def recover_original(self, record):
        require(record["writes_may_have_started"] is False)
        if "fence_intent" not in record or record.get("original_reopened"):
            return
        prepared = record["steps"]["prepare"]
        intent = record["fence_intent"]
        require(current_release(OPS) == self.original_ops and self.original_ops.name == intent["ops"])
        require(current_release(RECOVERY) == self.original_recovery
                and self.original_recovery.name == intent["recovery"])
        verify_ops(self.original_ops, ORIGINAL_SOURCE)
        verify_recovery(self.original_recovery, version=9)
        module = load_module("frozen_bindings", self.original_ops / "deploy/datastore-bindings.py")
        volumes = module.inspect_volumes(self.binding)
        old_binding = prepared["original_binding"]
        mounts = self.mounted_datastores(record)
        for writer, image in intent["writer_images"].items():
            if container_ids(writer):
                require(inspect_service(writer, running=None)["Image"] == image)
        require(read_record(self.old_images) == {"services": {name: {"image": image, "pull_policy": "never"}
                for name, image in intent["writer_images"].items()}})
        restarted = record.get("original_datastore_restart_pending", False)
        if not restarted and "routing" not in record:
            require({logical: container for logical, (_, container, _) in mounts.items()}
                    == intent["datastore_ids"])
            require(all(name == old_binding["volumes"][logical]["candidate"]["name"]
                        for logical, (name, _, _) in mounts.items()))
        if "routing" in record:
            if not restarted:
                self.writers_stopped()
            for logical, (volume, container, running) in mounts.items():
                if running and volume == self.binding["volumes"][logical]["candidate"]["name"]:
                    self.writers_stopped()
                    command([DOCKER, "stop", container], lock=self.lock, timeout=120)
            self.select_binding(record, old_binding)
        require(module.read_bindings() == old_binding and read_record(VOLUME_OVERLAY) == module.overlay_value(old_binding))
        require(self.backup.config_digest(self.backup.load_config([])) == prepared["original_config_sha256"])
        if not restarted and "cold_originals" in record:
            paths = selected_paths(self.request, volumes)
            for name, expected in record["cold_originals"].items():
                require(filesystem_evidence(paths[name][0]) == expected)
        if len(mounts) != 2 or any(
                not running or name != old_binding["volumes"][logical]["candidate"]["name"]
                for logical, (name, _, running) in mounts.items()):
            self.writers_stopped()
            record["original_datastore_restart_pending"] = True
            self.save(record)
            self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "postgres", "redis")
        module.check_running(old_binding)
        if not record.get("original_writers_reopen_pending"):
            verified = record["steps"].get("verify_original")
            if verified is not None:
                require(hash_json(self.canonical_original(self.original_ops)) == verified["canonical_sha256"])
            record["original_writers_reopen_pending"] = True
            self.save(record)
        self.dc(self.original_ops, "up", "-d", "--wait", "--no-build", "--no-deps", *WRITERS,
                images=self.old_images)
        original_serving(self.request, self.original_ops)
        record["original_reopened"] = True
        self.save(record)


def cutover(tested_source, stage_ops, activate_ops):
    # The entrypoint intentionally ignores every external routing/fixture env.
    require("BIRJA_BACKUP_LOCK_FD" not in os.environ)
    request = read_request(tested_source)
    archive, tree, context = verify_hosted(ROOT, tested_source, request)
    original = RECOVERY / "releases" / request["previous_archive_sha256"]
    verify_recovery(original, version=9)
    backup = load_module("original_backup", original / "deploy/backup-snapshot.py")
    with backup.acquire_operation_lock(LOCK) as lock:
        driver = ProductionCutover(request, archive, tree, context, backup, lock, stage_ops, activate_ops)
        supervise(driver, driver.record())


def cutover_datastore_ops():
    initial = read_record(OPS / "bond-cutover/maintenance.json")
    require(initial["scope"] == "production-bond-0031" and initial["writes_may_have_started"] is True)
    require(initial["hostname"] == socket.gethostname() and initial["steps"]["migrate"]["revision"] == "0031")
    manifest = initial["steps"]["prepare"]["ops_sha256"]
    require(hex_id(manifest))
    release = OPS / "releases" / manifest
    verify_ops(release, initial["source"])
    return release


def serving_evidence(ops, release, runtime, lock, *, expected_admission=None,
                     image_overlay=None, deploy_mode="bond-0031-cutover", datastore_ops=None):
    verify_ops(ops, release)
    head = command(["/usr/bin/git", "-C", APP, "rev-parse", "HEAD"]).decode().strip()
    require(release == head and current_release(OPS) == ops)
    require(not (STATE / "deploy.pending").exists())
    latest = protected(STATE / "deploys.log").read_text().splitlines()[-1].split()
    require(len(latest) == 4 and latest[1] == release and latest[3] == deploy_mode)
    module = load_module("serving_bindings", (datastore_ops or ops) / "deploy/datastore-bindings.py")
    binding = module.read_bindings()
    module.inspect_volumes(binding)
    module.check_running(binding)
    image_overlay = image_overlay if image_overlay is not None else OPS / "bond-cutover/images.json"
    _, _, config = render(ops, image_overlay=image_overlay, lock=lock)
    verify_effective(config, binding, module, runtime=runtime)
    statuses = {}
    for service in WRITERS:
        running = inspect_service(service)
        require(running["Image"] == runtime and running["State"]["Health"]["Status"] == "healthy")
        require(running["Config"]["Cmd"] == config["services"][service]["command"])
        require(set(running["NetworkSettings"]["Networks"]) == {"birja-prod_app", "birja-prod_data"})
        environment = read_environment(running["Config"]["Env"])
        role_binding(environment, service)
        require(all(environment.get(key) == value for key, value in
                    config["services"][service]["environment"].items()))
        statuses[service] = running["Id"]
    app = decode(command([DOCKER, "exec", statuses["backend"], "python", "-m",
                          "app.tasks.bond_release_status", "check-admitted"], accepted=(0, 1)))
    require(app["status"] in {"ready", "refused"})
    items = app.get("issues", [])
    require(isinstance(items, list) and (len(items) == 2 and app["revision"] == "0031"
            or not items and app["status"] == "refused" and app.get("revision") is None))
    issues = {}
    for item in items:
        category = item["category"]
        require(category not in issues and item["issue_key"] == COHORTS.get(category))
        issues[category] = {key: item[key] for key in ("issue_key", "status", "reason", "input_digest",
                            "contract_digest", "expires_at", "next_open_at", "observed_on",
                            "version_id", "contract_review_id")}
    admission = None
    trading_reason = app.get("reason", "admission_refused")
    if app["status"] == "ready":
        try:
            admitted = admission_evidence(app)
        except ValueError:
            trading_reason = "admission_expired_or_invalid"
        else:
            if expected_admission is None or same_inputs(admitted, expected_admission):
                admission = admitted
                trading_reason = "admitted"
            else:
                trading_reason = "admission_differs_from_writer_boundary"
    scheduler = decode(command([DOCKER, "exec", statuses["scheduler"], "python", "-m",
                                "app.tasks.bond_release_status", "check-scheduler"]))
    require(scheduler["revision"] == "0031" and scheduler["status"] == "ready"
            and scheduler["mode"] == "serving" and scheduler["reason"] == "cycle_completed")
    require(offset_datetime(scheduler["cycle_completed_at"]) <= offset_datetime(scheduler["checked_at"]))
    dividend = decode(command([DOCKER, "exec", statuses["scheduler"], "python", "-m",
                               "app.tasks.stock_dividend_activation", "--check"]))
    require(dividend["revision"] == "0031" and dividend["status"] in {"ready", "disabled"})
    return {"ready": admission is not None, "runtime_ready": True, "trading_ready": admission is not None,
            "trading_reason": trading_reason, "admission": admission,
            "source": release, "revision": "0031", "runtime": runtime,
            "volumes": {name: pair["candidate"] for name, pair in binding["volumes"].items()},
            "issues": issues, "scheduler": scheduler, "dividends": dividend,
            "checked_at": datetime.now(timezone.utc).isoformat()}


def with_active_stage(action, *, verify_backup_config=None):
    recovery = current_release(RECOVERY)
    verify_recovery(recovery, version=10)
    backup = load_module("active_backup", recovery / "deploy/backup-snapshot.py")
    require("BIRJA_BACKUP_LOCK_FD" not in os.environ)
    with backup.acquire_operation_lock(LOCK) as lock:
        ops = current_release(OPS)
        maintenance = OPS / "bond-cutover/maintenance.json"
        record = read_record(maintenance)
        require(record["writes_may_have_started"] is True and record["scope"] == "production-bond-0031")
        require(record["hostname"] == socket.gethostname() and current_release(RECOVERY) == recovery)
        selected = record["steps"]["select_recovery"]
        runtime = record["steps"]["prepare"]["runtime"]
        ops_sha = record["steps"]["prepare"]["ops_sha256"]
        image_overlay = None
        deploy_mode = "bond-0031-cutover"
        update_file = OPS / "bond-runtime-update/current.json"
        if update_file.exists() or update_file.is_symlink():
            pending = read_record(update_file)
            manifest = verify_ops(ops, pending["source"])
            runner_path = "deploy/bond-runtime-update.py"
            require(runner_path in manifest["files"])
            runner = load_module("active_bond_runtime", ops / runner_path)
            record = runner.active_receipt(SimpleNamespace(
                OPS=OPS, DATASTORES=DATASTORES, read_record=read_record, require=require,
                hex_id=hex_id, offset_datetime=offset_datetime, digest=digest, protected=protected,
            ))
            require(record == pending)
            runtime = record["runtime"]
            ops_sha = record["ops_sha256"]
            selected = record
            image_overlay = OPS / "bond-runtime-update" / record["source"] / "images.json"
            deploy_mode = "bond-0031-runtime-update"
        verify_ops(ops, record["source"])
        require(record["archive_sha256"] == recovery.name)
        require(ops.name == ops_sha)
        config = backup.load_config([])
        require(config["release"] == record["source"] and str(ops / "MANIFEST.json") in config["recovery_files"])
        require(selected["archive_sha256"] == recovery.name)
        if verify_backup_config is None:
            require(selected["backup_config_sha256"] == backup.config_digest(config))
        else:
            verify_backup_config(backup, config, lock)
        if image_overlay is None:
            report = serving_evidence(ops, record["source"], runtime, lock)
        else:
            report = serving_evidence(ops, record["source"], runtime, lock, image_overlay=image_overlay,
                                      deploy_mode=deploy_mode, datastore_ops=cutover_datastore_ops())
            require(record["volumes"] == report["volumes"])
        return action(record, report, backup, config, lock)


def status(*, dividend=False):
    report = with_active_stage(lambda _record, report, *_: report["dividends"] if dividend else report)
    print(encode(report).decode())
    if not dividend and not report["trading_ready"]:
        raise SystemExit(1)


def verify_maintenance(file):
    def verified(active_record, status_report, *_):
        require(file == OPS / "bond-cutover/maintenance.json")
        record = read_record(file)
        historical = active_record["scope"] == "production-bond-runtime-0031"
        if historical:
            require(active_record["initial_maintenance_sha256"] == digest(file))
        else:
            require(record == active_record)
        steps = record["steps"]
        require(set(steps) == {"prepare", "fence", "verify_original", "copy_original", "migrate",
                               "admit", "start_writers", "verify_serving", "select_recovery"})
        require(steps["migrate"]["revision"] == steps["start_writers"]["revision"] == "0031")
        require(steps["prepare"]["runtime"] == steps["migrate"]["runtime_image"] ==
                steps["start_writers"]["writer_image"] == steps["verify_serving"]["runtime"])
        if not historical:
            require(steps["prepare"]["runtime"] == status_report["runtime"])
        copy = steps["copy_original"]
        require(copy["canonical_verified"] is True and set(copy["contents"]) == DATASTORES.keys())
        require(all(copy["volumes"][name]["candidate"] == value for name, value in status_report["volumes"].items()))
        require(all(hex_id(steps["verify_original"][key]) for key in
                    ("snapshot_id", "manifest_sha256", "dump_sha256", "canonical_sha256")))
        require(status_report["runtime_ready"] is True and steps["verify_serving"]["runtime_ready"] is True)
        writer = record["writer_admission"]
        require(same_inputs(writer["packet"], writer["app"])
                and same_inputs(writer["app"], steps["admit"]["packet_admission"]))
        served = record.get("serving_admission")
        stage_ready = served is not None and same_inputs(served, writer["app"])
        result = {"ready": stage_ready and status_report["trading_ready"], "runtime_ready": True,
                  "rollout_admission_verified": stage_ready, "trading_ready": status_report["trading_ready"],
                  "trading_reason": status_report["trading_reason"],
                  "release": record["source"], "revision": "0031",
                  "archive_sha256": record["archive_sha256"], "maintenance_sha256": digest(file)}
        if historical:
            result["serving_release"] = active_record["source"]
        return result

    report = with_active_stage(verified)
    print(encode(report).decode())
    if not report["ready"]:
        raise SystemExit(1)


MONEY_FIELDS = ("face", "clean_amount", "accrued_interest", "total", "cash_before", "cash_delta",
                "cash_after", "face_before", "face_after", "basis_before", "basis_after")
CENT = Decimal("0.01")


def decimal_value(value, *, integer_digits=12):
    require(isinstance(value, str) and re.fullmatch(rf"-?\d{{1,{integer_digits}}}(?:\.\d{{1,64}})?", value))
    return Decimal(value)


def money_value(value):
    amount = decimal_value(value)
    require(amount == amount.quantize(CENT))
    return amount


def identifier(value):
    require(type(value) is int and 0 < value <= 9223372036854775807)
    return value


def validate_live_pass(value, source, archive):
    require(set(value) == {"format", "scope", "hostname", "source", "archive_sha256", "portfolio_id",
                           "user_id", "fills", "recovery", "daily_review", "replay"})
    require(type(value["format"]) is int and value["format"] == 1)
    require(value["scope"] == "production-bond-0031" and value["hostname"] == socket.gethostname())
    require(value["source"] == source and value["archive_sha256"] == archive)
    identifier(value["portfolio_id"])
    identifier(value["user_id"])
    fills = value["fills"]
    require(isinstance(fills, list) and len(fills) == 4)
    trade_ids, keys, confirmations, categories = set(), set(), set(), set()
    prior_by_issue, previous = {}, None
    for leg in fills:
        require(set(leg) == set(MONEY_FIELDS) | {"trade_id", "idempotency_key", "side", "issue_key",
                "preview_at", "preview_expires_at", "opens_at", "closes_at", "executed_at", "history",
                "confirmation_digest", "input_digest", "history_sha256", "source_id", "model_version"})
        trade_ids.add(identifier(leg["trade_id"]))
        keys.add(UUID(leg["idempotency_key"]))
        confirmations.add(leg["confirmation_digest"])
        require(all(hex_id(leg[key]) for key in ("input_digest", "confirmation_digest", "history_sha256")))
        require(leg["issue_key"] in COHORTS.values() and leg["side"] in {"buy", "sell"})
        categories.add((leg["issue_key"], leg["side"]))
        require(all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", leg[key])
                    for key in ("source_id", "model_version")))
        executed = offset_datetime(leg["executed_at"])
        require(offset_datetime(leg["opens_at"]) <= offset_datetime(leg["preview_at"]) <= executed)
        require(executed < min(offset_datetime(leg["closes_at"]), offset_datetime(leg["preview_expires_at"])))
        numbers = {key: money_value(leg[key]) for key in MONEY_FIELDS}
        face, delta = numbers["face"], numbers["cash_delta"]
        require(face == face.to_integral_value() and face > 0)
        require(numbers["clean_amount"] > 0 and numbers["accrued_interest"] >= 0)
        require(numbers["total"] == numbers["clean_amount"] + numbers["accrued_interest"])
        require(numbers["cash_after"] == numbers["cash_before"] + delta and numbers["cash_after"] >= 0)
        if leg["side"] == "buy":
            require(delta == -numbers["total"] and numbers["face_after"] == numbers["face_before"] + face)
            require(numbers["basis_after"] == numbers["basis_before"] - delta)
        else:
            require(delta == numbers["total"] and numbers["face_after"] == numbers["face_before"] - face >= 0)
            if face == numbers["face_before"]:
                require(numbers["basis_after"] == 0)
            else:
                # The shared ledger's cost_basis_after uses precision 50 for partial sales.
                with localcontext(prec=50):
                    removed = (numbers["basis_before"] * face / numbers["face_before"]
                               ).quantize(CENT, rounding=ROUND_HALF_EVEN)
                    require(numbers["basis_before"] - removed == numbers["basis_after"])
        prior = prior_by_issue.get(leg["issue_key"])
        if prior is not None:
            require(prior["side"] == "buy" and leg["side"] == "sell")
            require(money_value(prior["face_after"]) == numbers["face_before"])
            require(money_value(prior["basis_after"]) == numbers["basis_before"])
            require(money_value(prior["face_before"]) == numbers["face_after"])
        else:
            require(leg["side"] == "buy")
        if previous is not None:
            require(offset_datetime(previous["executed_at"]) <= executed)
            require(money_value(previous["cash_after"]) == numbers["cash_before"])
        history = leg["history"]
        require(history == {"trade_id": leg["trade_id"], "portfolio_id": value["portfolio_id"],
                            "issue_key": leg["issue_key"], "side": leg["side"],
                            "face": leg["face"], "cash_delta": leg["cash_delta"]})
        require(leg["history_sha256"] == hash_json(history))
        previous = leg
        prior_by_issue[leg["issue_key"]] = leg
    require(len(trade_ids) == len(keys) == len(confirmations) == len(categories) == 4)
    replay = value["replay"]
    require(set(replay) == {"trade_ids", "before_sha256", "after_sha256"}
            and replay["trade_ids"] == [leg["trade_id"] for leg in fills])
    require(hex_id(replay["before_sha256"]) and replay["before_sha256"] == replay["after_sha256"])
    return fills


def reconcile_database(record, lock):
    # Each interpolated value is an already validated positive integer. No
    # session secrets, user text, or driver settings enter the query.
    user, portfolio = identifier(record["user_id"]), identifier(record["portfolio_id"])
    ids = ",".join(str(identifier(leg["trade_id"])) for leg in record["fills"])
    query = f"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT to_jsonb(e) FROM (
 SELECT t.id AS trade_id, t.idempotency_key::text, t.side, i.issue_key,
        t.quantity::text AS face, f.clean_per_100::text, f.dirty_per_100::text,
        t.cash_delta::text, f.cash_before::text, t.cash_after::text, f.cash_after::text AS fact_cash_after,
        f.face_before::text, f.face_after::text, f.basis_before::text, f.basis_after::text,
        f.confirmation_digest, f.executed_at::text, v.digest AS input_digest, v.source_id, v.model_version
 FROM public.trades t JOIN public.bond_fill_facts f ON f.trade_id = t.id
 JOIN public.bond_issues i ON i.id = f.issue_id
 JOIN public.bond_input_versions v ON v.id = f.input_version_id
 JOIN public.accounts a ON a.id = t.portfolio_id AND a.user_id = t.user_id
 WHERE a.id = {portfolio} AND a.user_id = {user} AND a.closed_at IS NULL AND t.id IN ({ids})
) AS e ORDER BY trade_id;
SELECT json_build_object('cash', cash::text) FROM public.accounts
WHERE id = {portfolio} AND user_id = {user} AND closed_at IS NULL;
SELECT json_build_object('issue_key', i.issue_key, 'quantity', h.quantity::text, 'basis', h.cost_basis::text)
FROM public.holdings h JOIN public.bond_issues i ON i.coin_id = h.coin_id
WHERE h.portfolio_id = {portfolio} AND h.user_id = {user};
ROLLBACK;"""
    postgres = inspect_service("postgres")["Id"]
    rows = command([DOCKER, "exec", "-i", postgres, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                    "-U", "birja", "-d", "birja"], lock=lock, data=query.encode()).splitlines()
    results = [decode(row) for row in rows]
    db_fills = {item["trade_id"]: item for item in results if "trade_id" in item}
    require(len(db_fills) == 4)
    latest = {}
    for leg in record["fills"]:
        row = db_fills[leg["trade_id"]]
        face = money_value(row["face"])
        clean_per_100 = decimal_value(row["clean_per_100"], integer_digits=14)
        dirty_per_100 = decimal_value(row["dirty_per_100"], integer_digits=14)
        require(0 < clean_per_100 <= dirty_per_100)
        # Match bond_amounts: project the full-precision stored prices and round once at cents.
        with localcontext(prec=100):
            clean = (clean_per_100 * face / 100).quantize(CENT, rounding=ROUND_HALF_EVEN)
            total = (dirty_per_100 * face / 100).quantize(CENT, rounding=ROUND_HALF_EVEN)
        projected = {"clean_amount": clean, "accrued_interest": total - clean, "total": total}
        require(money_value(row["cash_delta"]) == (-total if row["side"] == "buy" else total))
        require(money_value(row["cash_after"]) == money_value(row["fact_cash_after"]))
        for key in MONEY_FIELDS:
            amount = projected[key] if key in projected else money_value(row[key])
            require(money_value(leg[key]) == amount)
        require(offset_datetime(leg["executed_at"]) == offset_datetime(row["executed_at"]))
        require(all(leg[key] == row[key] for key in ("issue_key", "side", "idempotency_key", "input_digest",
                                                    "confirmation_digest", "source_id", "model_version")))
        latest[leg["issue_key"]] = leg
    cash, = (item["cash"] for item in results if "cash" in item)
    require(money_value(cash) == money_value(record["fills"][-1]["cash_after"]))
    holdings = {item["issue_key"]: item for item in results if "quantity" in item}
    for issue, leg in latest.items():
        item = holdings.get(issue, {"quantity": "0", "basis": "0"})
        require(money_value(item["quantity"]) == money_value(leg["face_after"]))
        require(money_value(item["basis"]) == money_value(leg["basis_after"]))


def daily_review(value, release):
    require(set(value) == {"trigger", "checked_at", "service_invocation", "source", "owner",
                           "next_open_at", "evidence_deadline", "response_by", "result", "next_review_at"})
    require(value["source"] == release and value["owner"] == "operator")
    require(value["result"] in {"ready", "closed", "held"} and hex_id(value["service_invocation"], 32))
    trigger, checked, opening, deadline, response, followup = (
        offset_datetime(value[key]) for key in ("trigger", "checked_at", "next_open_at", "evidence_deadline",
                                                 "response_by", "next_review_at"))
    local = checked.astimezone(ZoneInfo("America/New_York"))
    require(trigger < checked <= datetime.now(timezone.utc) and local.weekday() < 5
            and (local.hour, local.minute) <= (8, 30))
    require(trigger.astimezone(timezone.utc).date() == checked.astimezone(timezone.utc).date())
    require((trigger.astimezone(timezone.utc).hour, trigger.astimezone(timezone.utc).minute) >= (3, 0))
    require(response == min(opening, deadline) and followup >= checked)
    if value["result"] in {"ready", "closed"}:
        require(response > checked)
    return trigger


def verify_live(file):
    require(file.parent == INPUTS and os.geteuid() == 0)

    def verified(maintenance, report, backup, config, lock):
        value = read_record(file)
        fills = validate_live_pass(value, maintenance["source"], maintenance["archive_sha256"])
        reconcile_database(value, lock)
        trigger = daily_review(value["daily_review"], maintenance["source"])
        timer = command(["/usr/bin/systemctl", "show", "birja-backup.timer", "--timestamp=unix",
                         "--property=LastTriggerUSec", "--value"], lock=lock).decode().strip()
        require(timer.startswith("@") and abs(float(timer[1:]) - trigger.timestamp()) < 1)
        invocation = command(["/usr/bin/systemctl", "show", "birja-backup.service", "--property=InvocationID",
                              "--value"], lock=lock).decode().strip()
        require(invocation == value["daily_review"]["service_invocation"])
        finished = backup.read_state(STATE / "backup", "last-success.json")
        restored = backup.read_state(STATE / "backup", "restore-last-success.json")
        require(finished == backup.read_state(STATE / "backup", "last-attempt.json"))
        require(restored == backup.read_state(STATE / "backup", "restore-last-attempt.json"))
        require(finished["ok"] is True and restored["ok"] is True)
        require(all(restored[key] == item for key, item in backup.recovery_binding(config).items()))
        require(restored["source_release"] == maintenance["source"] and restored["source_revision"] == "0031")
        require(restored["snapshot_id"] == finished["snapshot_id"])
        require(value["recovery"] == {key: restored[key] for key in ("snapshot_id", "manifest_sha256", "dump_sha256")})
        backup.data_time(finished, config)
        require(finished["data_epoch"] > max(offset_datetime(leg["executed_at"]).timestamp() for leg in fills))
        require(finished["epoch"] <= restored["started_epoch"] <= restored["completed_epoch"] <= time.time())
        require(report["trading_ready"] is True and report["revision"] == "0031")
        return {"ready": True, "release": maintenance["source"], "revision": "0031", "fills": 4,
                "live_receipt_sha256": digest(file)}

    print(encode(with_active_stage(verified)).decode())


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--bond-preflight", action="store_true")
    modes.add_argument("--verify-maintenance-receipt", type=Path)
    modes.add_argument("--verify-live-receipt", type=Path)
    parser.add_argument("--tested-source")
    args = parser.parse_args(argv)
    if args.bond_preflight:
        print(encode(preflight(read_request(args.tested_source))).decode())
    elif args.verify_maintenance_receipt:
        require(args.tested_source is None)
        verify_maintenance(args.verify_maintenance_receipt)
    else:
        require(args.tested_source is None)
        verify_live(args.verify_live_receipt)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        sys.exit("bond release verification failed (diagnostics redacted)")
