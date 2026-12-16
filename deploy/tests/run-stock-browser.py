#!/usr/bin/env python3
"""Run actual browser tests on a guarded disposable stack, never the dev stack."""

import argparse
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "birja-phase09-e2e-test"
BOND_INPUTS = ROOT / (
    ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json"
)
BOND_INPUT_TARGET = "/phase29-bond-inputs.json"
BOND_HELPERS = ROOT / "backend/tests/bond_payment_fixtures.py"
BOND_HELPER_TARGET = "/app/bond_payment_fixtures.py"
# The guarded dividend browser fixture also authenticates this synthetic role.
BOND_SCHEDULER_URL = "postgresql+asyncpg://birja_scheduler:syntheticSchedulerE2E@postgres:5432/birja"
METAL_INPUTS = ROOT / (
    ".planning/phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION-INPUTS.json"
)
METAL_INPUT_TARGET = "/phase32-metal-inputs.json"
METAL_INPUT_SHA256 = "e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70"
METAL_APP_URL = "postgresql+asyncpg://birja_app:syntheticAppE2E@postgres:5432/birja"
METAL_SERVICE_COMMAND = ["python", "/e2e/metal-price-fixture.py", "scheduler-service"]
STATIC_COMMAND = [
    "sh", "-c",
    "pnpm run build && exec pnpm exec vite preview --host 0.0.0.0 --port 5173 --strictPort",
]


def browser_specs(suite):
    retained = ('auth', 'csp', 'health', 'markets', 'trade', 'stocks',
                'stock-trades', 'stock-catalog', 'stock-actions', 'dividends-history',
                'portfolio-history', 'portfolio-ownership', 'portfolio-strategies',
                'portfolio-deletion', 'bond-trades', 'bond-payments', 'metal-trades',
                'metal-portfolio')
    selections = {'all': retained, 'stocks': ('stock-trades',),
                  'actions': ('stock-actions',), 'dividends': ('dividends-history',),
                  'catalog': ('stock-catalog',), 'bonds': ('bond-trades', 'bond-payments'),
                  'metals': ('metal-trades', 'metal-portfolio'),
                  'portfolios': ('portfolio-ownership', 'portfolio-strategies', 'portfolio-deletion')}
    if suite not in selections:
        raise ValueError('unsupported browser suite')
    return ['e2e/' + name + '.spec.ts' for name in selections[suite]]


def require_browser_specs(specs, *, directory=None):
    directory = directory or ROOT / 'frontend'
    for name in specs:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('missing or unsafe required browser journey: ' + name)


def source_snapshot():
    """Bind rendered review evidence to actual source, including uncommitted files."""
    paths = [ROOT / 'frontend/package-lock.json', ROOT / 'frontend/pnpm-lock.yaml',
             ROOT / 'frontend/Dockerfile', ROOT / 'frontend/vite.config.ts',
             ROOT / 'backend/Dockerfile', ROOT / 'backend/uv.lock',
             ROOT / 'docker-compose.yml', ROOT / 'docker-compose.prod.yml',
             BOND_INPUTS, BOND_HELPERS, METAL_INPUTS, Path(__file__),
             ROOT / 'deploy/db/bootstrap-roles.sql', ROOT / 'deploy/tests/test-dev-bootstrap.py',
             ROOT / 'deploy/tests/test-metal-compose.py',
             ROOT / 'deploy/tests/dividend-execution-fixture.py',
             ROOT / 'frontend/index.html', ROOT / 'frontend/public/brand/icon-96.png',
             ROOT / 'frontend/public/brand/logo-240.webp']
    for directory in ('frontend/src', 'frontend/e2e', 'backend/app', 'backend/alembic'):
        paths.extend(p for p in (ROOT / directory).rglob('*')
                     if p.is_file() and p.suffix in {'.ts', '.tsx', '.css', '.py', '.sql'})
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(paths))}


def finish_review(directory, source, commit, phase=12):
    if source != source_snapshot():
        raise RuntimeError('Source drift during browser proof')
    files = sorted(directory.iterdir())
    if not files or any(p.is_symlink() or p.suffix not in {'.png', '.html'} for p in files):
        raise RuntimeError('Missing or unsafe rendered review evidence')
    manifest = {'format': 1, 'synthetic': True, 'git_commit': commit,
                'source_sha256': source, 'native_200_percent_verified': False,
                'artifacts': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    with (directory / 'manifest.json').open('x') as output:
        json.dump(manifest, output, indent=2, sort_keys=True)
    links = ''.join('<li><a href="' + html.escape(p.name, quote=True) + '">' +
                    html.escape(p.stem) + '</a></li>' for p in files if p.suffix == '.html')
    with (directory / 'index.html').open('x') as output:
        output.write(f'<!doctype html><meta charset="utf-8"><title>Phase{phase} synthetic review</title>'
                     f'<h1>Phase{phase} portfolio review</h1><p>Read-only actual rendered synthetic pages. '
                     'Open each page and use your browser menu at 200% zoom; emulated reflow is not '
                     'native zoom acceptance. No action executes.</p><ul>' + links + '</ul>')
    for p in directory.iterdir():
        p.chmod(0o400)
    archive = directory.with_suffix('.zip')
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as output:
        for p in sorted(directory.iterdir()):
            output.write(p, p.name)
    archive.chmod(0o600)
    directory.chmod(0o500)
    print('REVIEW ' + str(archive), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("all", "stocks", "actions", "dividends", "portfolios", "catalog", "bonds", "metals"), default="all")
    parser.add_argument("--review-dir", type=Path, help="Exclusive synthetic Phase12 review directory under /tmp")
    parser.add_argument("--grep", help="Optional bounded Playwright test-name selector")
    parser.add_argument("--verify-bond-bootstrap", action="store_true",
                        help="Verify guarded fresh and upgraded bootstrap on the running backend image")
    args = parser.parse_args()
    if args.verify_bond_bootstrap and args.suite not in ("all", "bonds"):
        parser.error("--verify-bond-bootstrap requires the all or bonds suite")
    required_specs = browser_specs(args.suite)
    require_browser_specs(required_specs)
    source = source_snapshot()
    if args.grep is not None and (not args.grep or len(args.grep) > 256):
        parser.error("--grep must contain1..256 characters")
    os.umask(0o077)
    if args.review_dir is not None:
        target = args.review_dir
        if (not target.is_absolute() or target.parent != Path('/tmp')
                or not target.name.startswith(('birja-phase12-ui-review-', 'birja-phase14-ui-capture-')) or target.exists()
                or target.is_symlink()):
            parser.error('review-dir must be a new /tmp/birja-phase12-ui-review-* directory')
        target.mkdir(mode=0o700)
    work = Path(tempfile.mkdtemp(prefix="birja-phase09-browser-"))
    work.chmod(0o700)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    metal_fixture = args.suite in ("all", "metals")
    envfile = work / "synthetic.env"
    envfile.write_text(
        "ENV=dev\nPOSTGRES_USER=birja\nPOSTGRES_PASSWORD=synthetice2eonly\n"
        "POSTGRES_DB=birja\nREDIS_PASSWORD=syntheticredisE2E\n"
        "OTP_HMAC_SECRET=synthetic-e2e-only-otp-" + "a" * 64 + "\n"
        "JWT_SECRET=synthetic-e2e-only-jwt-" + "b" * 64 + "\n"
        "EMAIL_BACKEND=console\nPRICE_SOURCE=fake\n"
        "STOCK_DATA_ENABLED=false\nSTOCK_ACTIONS_ENABLED=false\n"
        f"METAL_COLLECTION_ENABLED={'true' if metal_fixture else 'false'}\n"
    )
    envfile.chmod(0o600)
    catalog_fixture = "1" if args.suite in ("all", "catalog") else "0"
    bond_fixture = args.suite in ("all", "bonds", "metals")
    compiled = bond_fixture or metal_fixture
    if metal_fixture and source[METAL_INPUTS.relative_to(ROOT).as_posix()] != METAL_INPUT_SHA256:
        raise RuntimeError("The retained metal qualification input does not match Phase 32")
    services = {
        name: {"restart": "no"}
        for name in ("postgres", "redis", "backend", "scheduler", "frontend")
    }
    services["postgres"].update(volumes="RESET", tmpfs=["/var/lib/postgresql:size=268435456"])
    services["redis"].update(
        volumes="RESET", tmpfs=["/data:size=67108864,uid=65532,gid=65532,mode=0750"]
    )
    services["backend"].update(
        volumes=[
            {
                "type": "bind",
                "source": str(ROOT / "frontend/e2e"),
                "target": "/e2e",
                "read_only": True,
            },
            {
                "type": "bind",
                "source": str(ROOT / "deploy/tests"),
                "target": "/browser-fixtures",
                "read_only": True,
            },
        ],
        environment={
            "BIRJA_E2E_GUARD": "phase09-isolated",
            "BIRJA_E2E_CATALOG": catalog_fixture,
            "BIRJA_E2E_BONDS": "1" if bond_fixture else "0",
            "BIRJA_E2E_ANCHOR": datetime.now(UTC).isoformat(),
            "COMPOSE_PROJECT_NAME": PROJECT,
            # The complete synthetic suite sends more than100 console codes.
            # Keep a finite owned-fixture budget; production defaults stay100.
            "RL_SEND_GLOBAL_LIMIT": "200",
        },
        command=[
            "sh",
            "-c",
            "python -m app.db.dev_bootstrap --migrate && exec python /e2e/stock-trade-fixture.py serve",
        ],
    )
    if bond_fixture:
        services["backend"]["volumes"].extend([
            {"type": "bind", "source": str(source_path), "target": target, "read_only": True}
            for source_path, target in ((BOND_INPUTS, BOND_INPUT_TARGET),
                                        (BOND_HELPERS, BOND_HELPER_TARGET))
        ])
    if compiled:
        services["backend"]["environment"]["BIRJA_E2E_BOND_SCHEDULER_URL"] = BOND_SCHEDULER_URL
        services["scheduler"]["environment"] = {"DATABASE_URL": BOND_SCHEDULER_URL}
        services["frontend"]["command"] = STATIC_COMMAND
        # Put bounded, disposable compiler output on tmpfs, leaving the built
        # source and dependencies untouched under the image's non-root UID.
        services["frontend"]["tmpfs"] = [
            "/app/node_modules/.tmp:size=16777216,uid=1000,gid=1000,mode=0750",
            "/app/node_modules/.vite-temp:size=16777216,uid=1000,gid=1000,mode=0750",
            "/app/dist:size=67108864,uid=1000,gid=1000,mode=0750",
        ]
        services["backend"]["tmpfs"] = ["/tmp:size=67108864,mode=1777"]
        services["scheduler"]["tmpfs"] = ["/tmp:size=67108864,mode=1777"]
    if metal_fixture:
        metal_clock = work / "metal-clock"
        metal_clock.write_text("initial\n")
        metal_clock.chmod(0o644)
        metal_clock_mount = {"type": "bind", "source": str(metal_clock),
                             "target": "/metal-e2e-clock", "read_only": True}
        qualification_mount = {"type": "bind", "source": str(METAL_INPUTS),
                               "target": METAL_INPUT_TARGET, "read_only": True}
        services["backend"]["volumes"].append(qualification_mount)
        services["backend"]["environment"].update(BIRJA_E2E_METALS="1",
                                                    BIRJA_E2E_METAL_APP_URL=METAL_APP_URL)
        services["scheduler"]["command"] = METAL_SERVICE_COMMAND
        services["scheduler"]["volumes"] = [
            services["backend"]["volumes"][0], qualification_mount, metal_clock_mount,
        ]
        # Metal reconciliation captures snapshots explicitly at fixture dates.
        # Keep the wall-clock scheduler from adding a third snapshot after 22:00 UTC.
        services["scheduler"]["environment"]["PORTFOLIO_DAILY_CAPTURE_ENABLED"] = "false"
        services["scheduler"]["environment"].update(BIRJA_E2E_METALS="1",
                                                      BIRJA_E2E_GUARD="phase09-isolated",
                                                      COMPOSE_PROJECT_NAME=PROJECT)
    services["frontend"]["ports"] = [f"127.0.0.1:{port}:5173"]
    # YAML reset tags remove base persistent mounts; the rest is JSON-compatible YAML.
    # Generate each service as a JSON object, replacing only the fixed RESET sentinel.
    chunks = ["name: " + PROJECT, "volumes: !reset {}", "services:"]
    for name, config in services.items():
        chunks.append("  " + name + ":")
        for key, value in config.items():
            rendered = "!reset []" if value == "RESET" else json.dumps(value)
            chunks.append("    " + key + ": " + rendered)
    override = work / "override.yml"
    override.write_text("\n".join(chunks) + "\n")
    # Retain only process/tool access, never provider/account/Compose interpolation values.
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "DOCKER_CONFIG", "XDG_RUNTIME_DIR")
        if key in os.environ
    }
    env.update(
        COMPOSE_FILE=str(ROOT / "docker-compose.yml") + ":" + str(override),
        COMPOSE_PROJECT_NAME=PROJECT,
        COMPOSE_ENV_FILES=str(envfile),
        COMPOSE_DISABLE_ENV_FILE="1",
        E2E_BASE_URL=f"http://localhost:{port}",
        PLAYWRIGHT_BROWSERS_PATH=os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")
        ),
        CI="1",
    )
    if args.review_dir is not None:
        env['BIRJA_PHASE12_REVIEW_DIR'] = str(args.review_dir)
        if args.review_dir.name.startswith('birja-phase14-ui-capture-'):
            env['BIRJA_PHASE14_REVIEW_DIR'] = str(args.review_dir)
    if bond_fixture:
        env['BIRJA_PHASE29_EVIDENCE'] = str(work)
        env['BIRJA_PHASE30_EVIDENCE'] = str(work)
    if metal_fixture:
        env['BIRJA_PHASE33_EVIDENCE'] = str(work)
    env['BIRJA_PHASE12_SOURCE'] = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if 'BIRJA_PHASE14_REVIEW_DIR' in env:
        env['BIRJA_PHASE14_SOURCE'] = env['BIRJA_PHASE12_SOURCE']
    dc = ["docker", "compose", "--env-file", str(envfile)]
    pw = [
        str(ROOT / "frontend/node_modules/.bin/playwright"),
        "test",
        "--config",
        str(ROOT / "frontend/playwright.config.ts"),
        "--workers=1",
        "--retries=0",
    ]
    pw.extend(required_specs)
    if args.grep is not None:
        pw.extend(["--grep", args.grep])

    def run(name, argv, timeout=600, required=True):
        print("START " + name, flush=True)
        started = time.monotonic()
        try:
            result = subprocess.run(
                argv,
                check=False,
                cwd=ROOT,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            output = error.stdout or ""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            stderr = error.stderr or ""
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")
            safe = re.sub(r"code=\d{6}", "code=******", re.sub(r"to=[^\s]+", "to=***", output + stderr))
            (work / (name + ".log")).write_text(safe)
            print(f"{name} timed out seconds={time.monotonic() - started:.1f}; evidence={work}", flush=True)
            raise
        safe = re.sub(r"code=\d{6}", "code=******", re.sub(r"to=[^\s]+", "to=***", result.stdout))
        (work / (name + ".log")).write_text(safe)
        print(
            f"{name} exit={result.returncode} seconds={time.monotonic() - started:.1f}",
            flush=True,
        )
        if required and result.returncode:
            raise RuntimeError(name + " failed; evidence=" + str(work))
        return result

    def scheduler_runtime(label):
        identities = {
            service: run(f"metal-{label}-{service}", dc + ["ps", "-q", service]).stdout.strip()
            for service in ("scheduler", "postgres")
        }
        if not all(re.fullmatch(r"[a-f0-9]{12,64}", value) for value in identities.values()):
            raise RuntimeError("Expected owned scheduler and PostgreSQL containers")
        image, started = run(f"metal-{label}-runtime", [
            "docker", "inspect", "--type", "container", "--format", "{{.Image}} {{.State.StartedAt}}",
            identities["scheduler"],
        ]).stdout.strip().split()
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
            raise RuntimeError("Expected exact metal scheduler runtime image")
        if not re.fullmatch(r"[0-9T:.-]+Z", started):
            raise RuntimeError("Expected UTC scheduler start time")
        return {"containers": identities, "image": image, "started_at": started}

    def scheduler_cycle(label, stage):
        """Bind a receipt to the owned service process and same PostgreSQL container."""
        runtime = scheduler_runtime(label)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            output = run(f"metal-{label}-log", dc + [
                "logs", "--no-color", "--no-log-prefix", "--since", runtime["started_at"], "scheduler",
            ], timeout=10).stdout
            records = [json.loads(line.removeprefix("METAL_E2E ")) for line in output.splitlines()
                       if line.startswith("METAL_E2E ")]
            if records:
                if len(records) != 1 or records[0]["stage"] != stage:
                    raise RuntimeError("Metal scheduler boot did not report the expected single stage")
                return {**records[0], **runtime}
            time.sleep(1)
        raise RuntimeError("Metal scheduler boot did not produce bounded receipt")

    def check_cycle(cycle, *, accepted, day):
        if (cycle["role"], cycle["accepted"], cycle["attempts"]) != (
            "birja_scheduler", accepted, int(accepted > 0),
        ):
            raise RuntimeError("Unexpected collection outcome from the active scheduler service")
        readiness = cycle["after"]
        if (readiness["schema_revision"] != "0034" or not readiness["ready"]
                or not readiness["collection_enabled"] or readiness["refusals"]
                or not readiness["collection"]["can_advance"]
                or [market["symbol"] for market in readiness["markets"]] != ["XAU", "XAG", "XPT"]
                or any(not market["eligible"] or market["mark"]["price_date"] != day
                       for market in readiness["markets"])
                or readiness["review"]["source"] != "worldspotrate"):
            raise RuntimeError("Metal readiness disagrees with active collector evidence")
        if not any(slot["state"] == "complete" and slot["slot"] == 1
                   and slot["utc_day"] == readiness["checked_at"][:10]
                   for slot in readiness["collection"]["slots"]):
            raise RuntimeError("Metal scheduler did not retain the expected UTC slot")

    def check_restart(before, after):
        if (before["containers"] != after["containers"] or before["image"] != after["image"]
                or datetime.fromisoformat(before["started_at"]) >= datetime.fromisoformat(after["started_at"])):
            raise RuntimeError("Scheduler restart did not retain the exact images and database authority")

    probes = (
        ("containers", ["ps", "-aq"]),
        ("networks", ["network", "ls", "-q"]),
        ("volumes", ["volume", "ls", "-q"]),
    )
    # Existing project resources belong to their caller. Never delete them to make room.
    for kind, command in probes:
        if run(
            "preexisting-" + kind,
            [
                "docker",
                *command,
                "--filter",
                "label=com.docker.compose.project=" + PROJECT,
            ],
        ).stdout.strip():
            raise RuntimeError("Existing browser project; refusing ownership and cleanup")
    print("EVIDENCE " + str(work), flush=True)
    try:
        cfg = json.loads(run("render", dc + ["config", "--format", "json"]).stdout)
        assert cfg["name"] == PROJECT and not cfg.get("volumes")
        for name, service in cfg["services"].items():
            assert not service.get("privileged") and not service.get("network_mode")
            assert service["restart"] == "no"
            if name == "backend":
                mounts = service.get("volumes", [])
                assert len(mounts) == 2 + 2 * bond_fixture + metal_fixture and mounts[0]["read_only"] and mounts[0]["target"] == "/e2e"
                assert mounts[0]["source"] == str(ROOT / "frontend/e2e")
                assert mounts[1]["read_only"] and mounts[1]["target"] == "/browser-fixtures"
                assert mounts[1]["source"] == str(ROOT / "deploy/tests")
                if bond_fixture:
                    for mount, source_path, target in zip(
                        mounts[2:4], (BOND_INPUTS, BOND_HELPERS), (BOND_INPUT_TARGET, BOND_HELPER_TARGET),
                        strict=True,
                    ):
                        assert (
                            mount["type"], mount["source"], mount["target"], mount["read_only"]
                        ) == ("bind", str(source_path), target, True)
                if metal_fixture:
                    assert all(mounts[-1].get(key) == value for key, value in qualification_mount.items())
            elif name == "scheduler" and metal_fixture:
                mounts = service.get("volumes", [])
                expected = services["scheduler"]["volumes"]
                assert len(mounts) == len(expected) and all(
                    all(mount.get(key) == value for key, value in wanted.items())
                    for mount, wanted in zip(mounts, expected, strict=True)
                )
            else:
                assert not service.get("volumes")
            if name != "frontend":
                assert not service.get("ports")
        assert cfg["services"]["frontend"]["ports"][0]["host_ip"] == "127.0.0.1"
        assert cfg["services"]["backend"]["environment"]["EMAIL_BACKEND"] == "console"
        assert cfg["services"]["backend"]["environment"]["ENV"] == "dev"
        assert cfg["services"]["backend"]["environment"]["BIRJA_E2E_CATALOG"] == catalog_fixture
        assert cfg["services"]["backend"]["environment"]["BIRJA_E2E_BONDS"] == (
            "1" if bond_fixture else "0"
        )
        assert cfg["services"]["scheduler"]["environment"]["METAL_COLLECTION_ENABLED"] == (
            "true" if metal_fixture else "false"
        )
        if compiled:
            assert cfg["services"]["frontend"]["command"] == STATIC_COMMAND
            assert cfg["services"]["scheduler"]["command"] == (
                METAL_SERVICE_COMMAND if metal_fixture else ["python", "-m", "app.tasks.scheduler"]
            )
            assert cfg["services"]["scheduler"]["environment"]["DATABASE_URL"] == BOND_SCHEDULER_URL
            assert cfg["services"]["backend"]["environment"]["BIRJA_E2E_BOND_SCHEDULER_URL"] == (
                BOND_SCHEDULER_URL
            )
        assert cfg["services"]["backend"]["environment"]["COMPOSE_PROJECT_NAME"] == PROJECT
        assert cfg["services"]["backend"]["environment"]["RL_SEND_GLOBAL_LIMIT"] == "200"
        assert cfg["services"]["backend"]["environment"]["STOCK_DATA_ENABLED"] == "false"
        assert cfg["services"]["scheduler"]["environment"]["PRICE_SOURCE"] == "fake"
        assert cfg["services"]["scheduler"]["environment"]["STOCK_ACTIONS_ENABLED"] == "false"
        if metal_fixture:
            assert cfg["services"]["scheduler"]["environment"]["PORTFOLIO_DAILY_CAPTURE_ENABLED"] == "false"
            run("metal-production-config", [sys.executable, str(ROOT / "deploy/tests/test-metal-compose.py")])
        run("build", dc + ["build", "backend", "scheduler", "frontend"], timeout=900)
        run(
            "up-data",
            dc + ["up", "--no-build", "-d", "--wait", "postgres", "redis"],
            timeout=180,
        )
        run(
            "isolated-operator",
            dc
            + [
                "exec",
                "-T",
                "postgres",
                "psql",
                "-U",
                "birja",
                "-d",
                "birja",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "CREATE ROLE birja_action_operator NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; CREATE ROLE birja_migrator LOGIN PASSWORD 'syntheticMigratorE2E' NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; GRANT CREATE ON SCHEMA public TO birja_migrator",
            ],
        )
        run('legacy-seed', dc + ['run', '--rm', '--no-deps', 'backend', 'python',
                                '/e2e/portfolio-browser-fixture.py', 'legacy'])
        run(
            "up-app",
            dc + ["up", "--no-build", "-d", "--wait", "--wait-timeout", "180"]
            + (["backend", "frontend"] if compiled else []),
            timeout=240,
        )
        if bond_fixture:
            publication = run('bond-publication', dc + [
                'exec', '-T', 'backend', 'python', '/e2e/stock-trade-fixture.py',
                'bond-publish',
            ])
            published = json.loads(publication.stdout)
            if (published["revision"], published["publisher"]) != ("0034", "birja_migrator"):
                raise RuntimeError("Unexpected bond candidate publication role or schema")
            run("enroll-bond-scheduler", dc + [
                "exec", "-T", "backend", "python", "/e2e/stock-trade-fixture.py", "bond-scheduler-enroll",
            ])
        if metal_fixture:
            metal_prepared = json.loads(run("metal-prepare", dc + [
                "exec", "-T", "backend", "python", "/e2e/stock-trade-fixture.py", "metal-prepare",
            ]).stdout)
            if metal_prepared != {"revision": "0034", "publisher": "birja_migrator",
                                  "app": "birja_app", "scheduler": "birja_scheduler"}:
                raise RuntimeError("Unexpected isolated metal authority")
        if compiled:
            run("up-scheduler", dc + [
                "up", "--no-build", "-d", "--wait", "--wait-timeout", "60", "scheduler",
            ])
            images = run('bond-images', dc + ['images', '--format', 'json'])
            backend = run("bond-backend-id", dc + ["ps", "-q", "backend"]).stdout.strip()
            if not re.fullmatch(r"[a-f0-9]{12,64}", backend):
                raise RuntimeError("Expected one owned backend container")
            runtime = run("bond-runtime-image", [
                "docker", "inspect", "--type", "container", "--format", "{{.Image}}", backend,
            ]).stdout.strip()
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", runtime):
                raise RuntimeError("Expected exact backend image SHA-256")
            if args.verify_bond_bootstrap:
                run("bond-dev-bootstrap", [
                    sys.executable, str(ROOT / "deploy/tests/test-dev-bootstrap.py"), "--revision", "0034", "--image", runtime,
                ], timeout=900)
        if metal_fixture:
            metal_initial = scheduler_cycle("first", "initial")
            check_cycle(metal_initial, accepted=3, day="2026-12-09")
            if metal_initial["before"]["ready"] or "market_unavailable" not in metal_initial["before"]["refusals"]:
                raise RuntimeError("No pre-collection market refusal in the empty fixture")
            run("metal-restart-spent-slot", dc + ["restart", "--timeout", "20", "scheduler"], timeout=45)
            metal_restarted = scheduler_cycle("spent", "initial")
            check_restart(metal_initial, metal_restarted)
            check_cycle(metal_restarted, accepted=0, day="2026-12-09")
            if metal_restarted["before"] != metal_initial["after"] or metal_restarted["after"] != metal_initial["after"]:
                raise RuntimeError("Restart changed the spent slot or prior eligible observations")
        run("browser-" + args.suite, pw, timeout=1800 if args.suite == "all" else 900)
        if metal_fixture:
            # The bond journey recreates the scheduler to verify receipt replay.
            # Carry its image and database through the browser suite, then bind
            # the later-day restart to the scheduler instance now running.
            metal_before_later = scheduler_runtime("before-later")
            if (metal_restarted["containers"]["postgres"] != metal_before_later["containers"]["postgres"]
                    or metal_restarted["image"] != metal_before_later["image"]):
                raise RuntimeError("Browser suite changed the metal scheduler image or database")
            if (args.suite == "metals" and metal_restarted["containers"]["scheduler"]
                    != metal_before_later["containers"]["scheduler"]):
                raise RuntimeError("Metals browser suite replaced its scheduler container")
            metal_clock.write_text("later\n")
            run("metal-restart-later-day", dc + ["restart", "--timeout", "20", "scheduler"], timeout=45)
            metal_later = scheduler_cycle("later", "later")
            check_restart(metal_before_later, metal_later)
            check_cycle(metal_later, accepted=3, day="2026-12-14")
            if source != source_snapshot():
                raise RuntimeError('Source drift during metal candidate proof')
            metal_candidate = {
                'git_commit': env['BIRJA_PHASE12_SOURCE'], 'source_sha256': source,
                'project': PROJECT, 'suite': args.suite, 'grep': args.grep,
                'compiled_frontend': True, 'runtime_images': json.loads(images.stdout),
                'backend_runtime_id': runtime, 'qualified_input_sha256': METAL_INPUT_SHA256,
                'authority': metal_prepared, 'first_publication': metal_initial,
                'spent_slot_restart': metal_restarted,
                'before_subsequent_restart': metal_before_later, 'subsequent_publication': metal_later,
            }
            (work / 'metal-candidate.json').write_text(json.dumps(metal_candidate, indent=2) + '\n')
        if bond_fixture:
            if source != source_snapshot():
                raise RuntimeError('Source drift during bond candidate proof')
            manifest = {
                'git_commit': env['BIRJA_PHASE12_SOURCE'], 'source_sha256': source,
                'project': PROJECT, 'suite': args.suite, 'grep': args.grep,
                'compiled_frontend': True,
                'runtime_images': json.loads(images.stdout),
                'backend_runtime_id': runtime,
                'bootstrap_verified': args.verify_bond_bootstrap,
                'publication': published,
            }
            (work / 'bond-candidate.json').write_text(json.dumps(manifest, indent=2) + '\n')
        if args.review_dir is not None:
            finish_review(args.review_dir, source, env['BIRJA_PHASE12_SOURCE'],
                          phase=14 if 'BIRJA_PHASE14_REVIEW_DIR' in env else 12)
    except Exception:
        run(
            "startup-diagnostics",
            dc + ["logs", "--no-color", "--tail", "80"],
            required=False,
        )
        raise
    finally:
        run("cleanup", dc + ["down", "--volumes", "--remove-orphans"], required=False)
        for kind, command in probes:
            assert not run(
                "remaining-" + kind,
                [
                    "docker",
                    *command,
                    "--filter",
                    "label=com.docker.compose.project=" + PROJECT,
                ],
            ).stdout.strip(), "Owned browser resources remain: " + kind


if __name__ == "__main__":
    main()
