#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
python3 - "$ROOT" <<'PY'
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

root = Path(sys.argv[1]).resolve()
project = os.environ.get("BIRJA_TEST_PROJECT", "birja-test")
dynamic = re.fullmatch(
    r"birja-(?:dividend-recovery-phase31|metal-recovery-phase35)-preflight-[a-f0-9]{16}", project
) is not None
if not re.fullmatch(
    r"birja-(?:test|p14-15(?:-[a-z0-9]+)?|p14-16-preflight|p15-01-preflight|(?:dividend-recovery-phase31|metal-recovery-phase35)-preflight-[a-f0-9]{16})",
    project,
):
    raise ValueError("explicit owned or authenticated campaign test project required")
config_file = root / "docker-compose.test.yml"
compose_base = ["docker", "compose", "--env-file", "/dev/null", "-p", project]
compose = compose_base + ["-f", str(config_file)]
datastores = ["bash", "deploy/datastores/build.sh"]
env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
env.update(ENV="test", PRICE_SOURCE="fake", EMAIL_BACKEND="console",
           DATABASE_URL="postgresql+asyncpg://birja_test:test@127.0.0.1:55432/birja_test",
           REDIS_URL="redis://:test@127.0.0.1:56379/0",
           OTP_HMAC_SECRET="synthetic-db-config-otp-" + "x" * 40,
           JWT_SECRET="synthetic-db-config-jwt-" + "y" * 40,
           COMPOSE_PROJECT_NAME=project, COMPOSE_DISABLE_ENV_FILE="1",
           UV_NO_SYNC="1", UV_OFFLINE="1")
def output(argv):
    return subprocess.check_output(argv, cwd=root, env=env, text=True, timeout=30)


def loopback_manifest(directory):
    settings = json.loads(output(compose + ["config", "--format", "json"]))
    images = dict(line.split() for line in output(datastores + ["--verify"]).splitlines())
    expected = {"postgres": 5432, "redis": 6379}
    assert set(settings["services"]) == set(expected)
    settings.pop("name", None)
    settings["networks"] = {"default": {}}
    for service, port in expected.items():
        service_config = settings["services"][service]
        assert re.fullmatch(r"sha256:[a-f0-9]{64}", images[service])
        service_config["image"] = images[service]
        service_config.pop("build", None)
        published, = service_config["ports"]
        assert (published["host_ip"], published["target"], published["protocol"]) == ("127.0.0.1", port, "tcp")
        published["published"] = "0"
    path = Path(directory) / "dividend-replay-compose.json"
    path.write_text(json.dumps(settings))
    path.chmod(0o600)
    return path


manifest = None
if dynamic:
    manifest = tempfile.TemporaryDirectory(prefix="birja-backup-test-phase31-db-config-", dir="/tmp")
    config_file = loopback_manifest(manifest.name)
    compose = compose_base + ["-f", str(config_file)]
    env.update(BIRJA_DIVIDEND_TEST_PROJECT=project, BIRJA_DIVIDEND_TEST_COMPOSE=str(config_file))


def validate_stack(identities, image_ids):
    expected = json.loads(output(compose + ["config", "--format", "json"]))["services"]
    assert set(expected) == {"postgres", "redis"}
    rows = json.loads(output(["docker", "inspect", *identities]))
    assert len(rows) == 2, "Refuse partial or foreign test stack"
    seen = set()
    for row in rows:
        labels = row["Config"]["Labels"]
        service = labels.get("com.docker.compose.service")
        assert labels.get("com.docker.compose.project") == project
        assert labels.get("com.docker.compose.project.working_dir") == str(config_file.parent)
        assert labels.get("com.docker.compose.project.config_files") == str(config_file)
        assert service in expected and service not in seen
        seen.add(service)
        assert row["State"]["Status"] == "running"
        assert row["State"].get("Health", {}).get("Status") == "healthy"
        image = expected[service]["image"]
        assert row["Config"]["Image"] == image
        assert row["Image"] == image_ids[service], "Refuse a different datastore image"
        ports = row["NetworkSettings"]["Ports"]
        if dynamic:
            port, = expected[service]["ports"]
            socket = f"{port['target']}/{port['protocol']}"
            assert set(ports) == {socket}
            actual, = ports[socket]
            assert actual["HostIp"] == "127.0.0.1" and 1024 <= int(actual["HostPort"]) <= 65535
            variable, address = (
                ("DATABASE_URL", "postgresql+asyncpg://birja_test:test@127.0.0.1:" + actual["HostPort"] + "/birja_test")
                if service == "postgres" else
                ("REDIS_URL", "redis://:test@127.0.0.1:" + actual["HostPort"] + "/0")
            )
            env[variable] = address
            env["TEST_" + variable] = address
        else:
            assert ports == {str(port["target"]) + "/" + port["protocol"]:
                             [{"HostIp": port["host_ip"], "HostPort": str(port["published"])}]
                             for port in expected[service]["ports"]}
        assert set(row["NetworkSettings"]["Networks"]) == {project + "_default"}
    assert seen == set(expected)


# This script also runs inside the complete security campaign. Reuse its
# authenticated, healthy stack without adopting its cleanup ownership.
existing = output(compose + ["ps", "--all", "-q"]).splitlines()
started = time.monotonic()
status = 1
owns_stack = not existing
if dynamic and not owns_stack:
    raise ValueError("refuse a pre-existing dynamic Phase 31 stack")
if owns_stack:
    for kind in ("network", "volume"):
        if output(["docker", kind, "ls", "-q", "--filter",
                   "label=com.docker.compose.project=" + project]).strip():
            raise ValueError("refuse orphaned caller resources before acquiring stack ownership")
try:
    try:
        verified = output(datastores + ["--verify"])
    except subprocess.CalledProcessError:
        if not owns_stack:
            raise
        subprocess.run(datastores, cwd=root, env=env, check=True, timeout=300)
        verified = output(datastores + ["--verify"])
    image_ids = dict(line.split() for line in verified.splitlines())
    if owns_stack:
        subprocess.run(compose + ["up", "--no-build", "-d", "--wait"], cwd=root, env=env, check=True, timeout=120)
        existing = output(compose + ["ps", "--all", "-q"]).splitlines()
    validate_stack(existing, image_ids)
    print(f"test-db-config owns_stack={str(owns_stack).lower()}", flush=True)
    print(f"test-db-config fixture setup: {time.monotonic() - started:.3f}s", flush=True)
    tests_started = time.monotonic()
    status = subprocess.run(
        ["uv", "run", "--locked", "--no-sync", "pytest", "-q", "tests/test_db_connection.py",
         "tests/test_config.py", "tests/test_config_scheduler.py", "tests/test_config_prices.py",
         "tests/test_health.py", "tests/test_scheduler_loop.py",
         "tests/test_portfolio_closure_authority.py::test_named_closure_is_atomic_immutable_and_preserves_finances",
         "tests/test_portfolio_creation.py::test_actual_app_lost_response_replay_normalization_rename_and_conflict",
         "tests/test_portfolio_management_admission.py::test_complete_current_and_actual_retained_source_refusal"],
        cwd=root / "backend", env=env, timeout=180,
    ).returncode
    print(f"test-db-config focused tests: {time.monotonic() - tests_started:.3f}s", flush=True)
finally:
    if owns_stack:
        cleanup = subprocess.run(compose + ["down", "-v"], cwd=root, env=env, timeout=120)
        if status == 0 and cleanup.returncode:
            status = cleanup.returncode
    if manifest is not None:
        manifest.cleanup()
sys.exit(status)
PY
