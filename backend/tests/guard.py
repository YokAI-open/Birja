"""Refuse to run tests against anything but the isolated test stack."""

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

_LOCAL_HOSTS = {"127.0.0.1", "localhost"}
_TEST_DB_PORT = 55432
_TEST_REDIS_PORT = 56379


def dividend_replay_stack() -> tuple[Path, str] | None:
    configured = os.environ.get("BIRJA_DIVIDEND_TEST_COMPOSE")
    project = os.environ.get("BIRJA_DIVIDEND_TEST_PROJECT")
    if configured is None and project is None:
        return None
    if (
        not configured
        or not project
        or not re.fullmatch(r"birja-dividend-recovery-[a-z0-9_-]+", project)
    ):
        raise RuntimeError("Owned dividend recovery project required")
    source = Path(configured)
    if (
        source != source.resolve(strict=True)
        or source.parent.parent != Path("/tmp")  # noqa: S108 - owned synthetic path guard
        or not source.parent.name.startswith("birja-backup-test-")
        or source.name != "dividend-replay-compose.json"
        or source.stat().st_uid != os.getuid()
        or source.stat().st_mode & 0o077
        or source.parent.stat().st_uid != os.getuid()
        or source.parent.stat().st_mode & 0o077
    ):
        raise RuntimeError("Owned dividend recovery Compose file required")
    return source, project


def recovery_ports(source: Path, project: str) -> tuple[int, int]:
    """Accept only container-owned loopback ports for the selected disposable stack."""
    docker = ["/usr/bin/docker"]
    identities = subprocess.check_output(  # noqa: S603 - fixed Docker command and validated project
        docker + ["ps", "-q", "--filter", f"label=com.docker.compose.project={project}"],
        text=True,
        timeout=30,
    ).splitlines()
    if len(identities) != 2 or not all(re.fullmatch(r"[a-f0-9]{12,64}", key) for key in identities):
        raise RuntimeError("Exact dividend recovery container pair required")
    containers = json.loads(
        subprocess.check_output(  # noqa: S603 - inspected container ID format validated above
            docker + ["inspect", "--type", "container", *identities], timeout=30
        )
    )
    spec = json.loads(source.read_text())
    services = spec["services"]
    network = project + "_default"
    if (
        set(services) != {"postgres", "redis"}
        or spec["networks"] != {"default": {}}
        or subprocess.check_output(  # noqa: S603 - fixed Docker command and validated network name
            docker
            + [
                "network",
                "inspect",
                "--format",
                '{{index .Labels "com.docker.compose.project"}} {{.Driver}} {{.Scope}}',
                network,
            ],
            text=True,
            timeout=30,
        ).strip()
        != f"{project} bridge local"
    ):
        raise RuntimeError("Owned dividend recovery network required")
    ports = {}
    for container in containers:
        config = container["Config"]
        labels = config["Labels"]
        service = labels["com.docker.compose.service"]
        image = config["Image"]
        if (
            service not in {"postgres", "redis"}
            or service in ports
            or labels["com.docker.compose.project"] != project
            or labels["com.docker.compose.project.config_files"] != str(source)
            or labels["com.docker.compose.project.working_dir"] != str(source.parent)
            or container["State"].get("Health", {}).get("Status") != "healthy"
            or image != services[service]["image"]
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", image)
            or container["Image"] != image
        ):
            raise RuntimeError("Exact dividend recovery service identity required")
        configured = services[service]["ports"]
        target = "5432/tcp" if service == "postgres" else "6379/tcp"
        observed = container["NetworkSettings"]["Ports"]
        if (
            configured
            != [
                {
                    "target": int(target.split("/")[0]),
                    "published": "0",
                    "protocol": "tcp",
                    "host_ip": "127.0.0.1",
                    "mode": "ingress",
                }
            ]
            or set(container["NetworkSettings"]["Networks"]) != {network}
            or set(observed) != {target}
            or len(observed[target]) != 1
            or observed[target][0]["HostIp"] != "127.0.0.1"
            or not re.fullmatch(r"[1-9][0-9]{0,4}", observed[target][0]["HostPort"])
        ):
            raise RuntimeError("Exact dividend recovery loopback address required")
        ports[service] = int(observed[target][0]["HostPort"])
    return ports["postgres"], ports["redis"]


def recovery_postgres_exec() -> list[str] | None:
    """Reuse the verified scratch identity for tests that exercise psql scripts."""
    replay = dividend_replay_stack()
    if replay is None:
        return None
    source, project = replay
    recovery_ports(source, project)
    return [
        "/usr/bin/docker",
        "compose",
        "--env-file",
        "/dev/null",
        "-p",
        project,
        "-f",
        str(source),
        "exec",
        "-T",
        "postgres",
    ]


def ensure_test_stack(database_url: str, redis_url: str) -> None:
    db = urlsplit(database_url.replace("+asyncpg", "", 1))
    redis = urlsplit(redis_url)
    db_name = db.path.lstrip("/")

    replay = dividend_replay_stack()
    if replay:
        if (db.username, db.password, db.path, db.query) != (
            "birja_test",
            "test",
            "/birja_test",
            "",
        ) or (redis.username, redis.password, redis.path, redis.query) != ("", "test", "/0", ""):
            raise RuntimeError("Exact dividend recovery synthetic credentials required")
        db_port, redis_port = recovery_ports(*replay)
    else:
        db_port, redis_port = _TEST_DB_PORT, _TEST_REDIS_PORT

    if db.hostname not in _LOCAL_HOSTS or db.port != db_port:
        raise RuntimeError(
            f"Refusing to run tests: database must be on 127.0.0.1:{db_port} "
            f"(got host={db.hostname!r}, port={db.port!r})"
        )
    if not db_name.endswith("_test"):
        raise RuntimeError(f"Refusing to run tests: database name {db_name!r} must end in '_test'")
    if redis.hostname not in _LOCAL_HOSTS or redis.port != redis_port:
        raise RuntimeError(
            f"Refusing to run tests: Redis must be on 127.0.0.1:{redis_port} "
            f"(got host={redis.hostname!r}, port={redis.port!r})"
        )
