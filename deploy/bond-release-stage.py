#!/usr/bin/env python3
"""Verify and promote the reviewed 0031 release on the selected datastores."""

import argparse
from datetime import datetime, timezone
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
from urllib.parse import urlsplit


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


def command(args, *, env=None, data=None, timeout=60, lock=None):
    result = subprocess.run(
        [str(arg) for arg in args], input=data, capture_output=True, check=False,
        env=ENV if env is None else env, timeout=timeout,
        pass_fds=(lock.fileno(),) if lock is not None else (),
    )
    require(result.returncode == 0)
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
    require(payload["version"] == version and payload["revision"] == {9: "0029", 10: "0031"}[version])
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


def verify_hosted(root, tested_source, request):
    git = verified_checkout(root, tested_source)
    context = command([*git, "archive", tested_source, "backend"], timeout=120)
    tree = command([*git, "rev-parse", tested_source + "^{tree}"]).decode().strip()
    context_sha = hashlib.sha256(context).hexdigest()
    path = protected(INPUTS / "ci", directory=True, private=True)
    runner = protected(root / "deploy/tests/run-portfolio-validation.py")
    result = command([
        "/usr/bin/python3", "-I", runner, "--phase", "31", "--suite", "recovery-successor",
        "--verify-successor-receipt", tested_source, "--receipt-dir", path,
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
    for issue in report["issues"]:
        category = issue["category"]
        require(category in COHORTS and category not in evidence and issue["issue_key"] == COHORTS[category])
        require(issue["status"] == "ready" and issue["reason"] in {"open", "market_closed"})
        require(hex_id(issue["input_digest"]) and hex_id(issue["contract_digest"]))
        require(offset_datetime(issue["expires_at"]) > datetime.now(timezone.utc))
        evidence[category] = {
            key: issue[key] for key in ("issue_key", "status", "reason", "input_digest",
                                        "contract_digest", "expires_at", "next_open_at")
        }
    return evidence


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
    require(row["Id"] == ids[0] and row["State"]["Running"] is running)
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


def original_serving(request, release):
    verify_ops(release, ORIGINAL_SOURCE)
    git = ["/usr/bin/git", "-C", APP]
    require(command([*git, "rev-parse", "HEAD"]).decode().strip() == ORIGINAL_SOURCE)
    require(command([*git, "status", "--porcelain", "-z"]) in (b"", b" M deploy/deploy.sh\x00"))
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
    issues = check_packets(runtime, packet_bytes(request))
    return {"source": request["release"], "tree": tree, "archive_sha256": digest(archive),
            "runtime_image": runtime, "original_images": old_images, "issues": issues,
            "original_posture_sha256": hash_json(posture), "dividend_posting": dividend["posting_enabled"],
            "ready": True}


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


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--bond-preflight", action="store_true", required=True)
    parser.add_argument("--tested-source", required=True)
    args = parser.parse_args(argv)
    print(encode(preflight(read_request(args.tested_source))).decode())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        sys.exit("bond release verification failed (diagnostics redacted)")
