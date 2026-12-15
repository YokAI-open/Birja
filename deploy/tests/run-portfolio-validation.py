#!/usr/bin/env python3
"""Local CI-equivalent qualification; synthetic endpoints and one owned archive.

No dependency installation, credentials from .env, or provider access is used.
The .gz filename is the fixed campaign name; the authenticated recovery format
remains the uncompressed, strict-member USTAR used by older consumers.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import tarfile
import re
import secrets
import stat
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = Path("/tmp/birja-phase14-proof/recovery.tar.gz")
PHASE15_ARCHIVE = Path("/tmp/birja-phase15-proof/recovery.tar.gz")
PHASE21_ARCHIVE = Path("/tmp/birja-backup-test-phase21-proof/recovery.tar.gz")
PHASE24_ARCHIVE = Path("/tmp/birja-backup-test-phase24-proof/recovery.tar.gz")
PHASE27_ARCHIVE = Path("/tmp/birja-backup-test-phase27-proof/recovery.tar.gz")
PHASE31_ARCHIVE = Path("/tmp/birja-backup-test-phase31-proof/recovery.tar.gz")
PHASE35_ARCHIVE = Path("/tmp/birja-backup-test-phase35-proof/recovery.tar.gz")
PHASE36_ARCHIVE = Path("/tmp/birja-backup-test-stock-cash-proof/recovery.tar.gz")
PHASE31_RECEIPT_DIRS = frozenset({
    Path("/etc/birja/bond-inputs/ci"),
    Path("/etc/birja/bond-inputs/runtime-ci"),
})
PHASE35_RECEIPT_DIRS = frozenset({Path("/etc/birja/metal-inputs/ci")})
PHASE14_SHA256 = "1a41c8b9a55986998e46ea6341dfea93dd2b7c8da0e0428af08251d21d6b742f"
PRESERVED_ARCHIVE = Path("/tmp/birja-phase13-proof/recovery.tar.gz")
PRESERVED_SHA256 = "6fb79a45ddcb10725b18fc756e71bd555c827a6e61a5a4a0bd2d183096114b92"
STAGES = ("image-transition", "retained-roundtrip", "current0023-cold",
          "roles", "tls-upgraded", "tls-fresh", "selected-rollback")
SUCCESSOR_STAGES = ("image-transition", "retained-roundtrip", "current0027-cold",
                    "roles", "tls-upgraded", "tls-fresh", "selected-rollback")
SUCCESSOR_PROFILE = "deploy-recovery-v8"
DAILY_VALUE_STAGES = (*SUCCESSOR_STAGES[:2], "current0028-cold", *SUCCESSOR_STAGES[3:])
DIVIDEND_LAUNCH_STAGES = (*SUCCESSOR_STAGES[:2], "current0029-cold", *SUCCESSOR_STAGES[3:])
BOND_STAGES = (*SUCCESSOR_STAGES[:2], "current0031-cold", *SUCCESSOR_STAGES[3:])
METAL_STAGES = ("image-transition", "retained-roundtrip", "populated0031-upgrade", "native0032-upgrade",
                "current0033-cold", "roles", "tls-upgraded", "tls-fresh", "selected-rollback")
STOCK_CASH_STAGES = (*METAL_STAGES[:4], "current0034-cold", *METAL_STAGES[5:])
PREDECESSOR_LANES = {24: "portfolio0027", 27: "portfolio0028", 31: "portfolio0029"}
SUCCESSORS = {
    21: (SUCCESSOR_PROFILE, 7, "0027", SUCCESSOR_STAGES),
    24: ("deploy-recovery-v9", 8, "0028", DAILY_VALUE_STAGES),
    27: ("deploy-recovery-v10", 9, "0029", DIVIDEND_LAUNCH_STAGES),
    31: ("deploy-recovery-v11", 10, "0031", BOND_STAGES),
    35: ("deploy-recovery-v12", 11, "0033", METAL_STAGES),
    36: ("deploy-recovery-v13", 12, "0034", STOCK_CASH_STAGES),
}
METAL_PHASES = {35, 36}
STACK = ["docker", "compose", "--env-file", "/dev/null", "-f", "docker-compose.test.yml"]
SCANNER = "aquasec/trivy@sha256:2e6c00d711ab4ae41d8a30c2c1fd3bd3b62704c177bb120f95012e939edfb3df"
RESTIC_SHA256 = "20d4142678d0d95ec11a4759def1b73fd9190abc9ca19e4b62d067c0b387e639"
SOURCE_SCOPES = ("backend", "frontend", "deploy", "nginx", ".github", "CLAUDE.md",
                 "docker-compose*.yml", ".gitignore", ".gitattributes")


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def child_path():
    # Keep the installed tools' real bin directories, never the caller's whole
    # PATH. /usr/sbin is required by the actual nginx configuration gate.
    approved_restic = Path("/tmp/birja-test-tools/restic-0.19.1/restic")
    directories = [str(approved_restic.parent)] if approved_restic.is_file() else []
    for name in ("uv", "node", "python3", "restic", "nginx", "docker"):
        executable = shutil.which(name)
        if executable:
            directories.append(str(Path(executable).resolve().parent))
    return os.pathsep.join(dict.fromkeys(directories + ["/usr/local/bin", "/usr/sbin", "/usr/bin", "/bin"]))


def environment():
    return {**{k: os.environ[k] for k in ("HOME", "LANG") if k in os.environ},
            "PATH": child_path(),
            "COMPOSE_DISABLE_ENV_FILE": "1", "ENV": "test", "PRICE_SOURCE": "fake",
            "UV_NO_SYNC": "1", "UV_OFFLINE": "1",
            "UV_CACHE_DIR": "/tmp/birja-test-tools/uv-cache",
            "EMAIL_BACKEND": "console", "DATABASE_URL": "postgresql+asyncpg://birja_test:test@127.0.0.1:55432/birja_test",
            "REDIS_URL": "redis://:test@127.0.0.1:56379/0",
            "OTP_HMAC_SECRET": "synthetic-only-validation-otp-" + "x" * 32,
            "JWT_SECRET": "synthetic-only-validation-jwt-" + "y" * 32}


def archive_for_phase(phase=14):
    if type(phase) is not int or phase not in {14, 15, *SUCCESSORS}:
        raise ValueError("explicit finite qualification phase required")
    return {
        14: ARCHIVE, 15: PHASE15_ARCHIVE, 21: PHASE21_ARCHIVE,
        24: PHASE24_ARCHIVE, 27: PHASE27_ARCHIVE, 31: PHASE31_ARCHIVE, 35: PHASE35_ARCHIVE,
        36: PHASE36_ARCHIVE,
    }[phase]


def validate_selection(suite, phase=14):
    archive = archive_for_phase(phase)
    if suite not in {"all-security", "recovery", "recovery-current", "recovery-successor"}:
        raise ValueError("explicit qualification suite required")
    if (phase in SUCCESSORS) != (suite == "recovery-successor"):
        raise ValueError("successor recovery requires an explicit qualified phase and recovery-successor")
    if suite == "recovery-current" and phase != 15:
        raise ValueError("current-only recovery requires explicit phase15")
    return archive


def preflight(suite, *, phase=14, run=subprocess.run, fixture_tail=True):
    archive = validate_selection(suite, phase)
    env = environment()
    tools = {}
    for name, args in (("uv", ["--version"]), ("node", ["--version"]),
                       ("python3", ["--version"]), ("restic", ["version"]),
                       ("nginx", ["-v"]), ("docker", ["--version"])):
        path = shutil.which(name, path=env["PATH"])
        if path is None:
            raise ValueError("required installed qualification tool missing: " + name)
        if name == "restic" and hashlib.sha256(Path(path).read_bytes()).hexdigest() != RESTIC_SHA256:
            raise ValueError("approved restic binary checksum required before execution")
        result = run([path, *args], env=env, capture_output=True, check=True, timeout=30)
        version = (result.stdout + result.stderr).decode().strip()
        if name == "node" and not version.startswith("v24."):
            raise ValueError("qualification requires installed Node24")
        if name == "restic" and not version.startswith("restic 0.19.1 "):
            raise ValueError("qualification requires approved restic0.19.1")
        tools[name] = {"path": path, "version": version}
    required = ["backend/.venv/bin/pytest", "backend/.venv/bin/ruff", "backend/.venv/bin/mypy"]
    if suite == "all-security":
        required += ["backend/.venv/bin/pip-audit"] + ["frontend/node_modules/.bin/" + name
            for name in ("prettier", "eslint", "tsc", "vitest", "vite", "playwright")]
    if any(not (ROOT / name).is_file() or not os.access(ROOT / name, os.X_OK) for name in required):
        raise ValueError("installed locked qualification binaries required; no automatic installation")
    sources = load("portfolio-sources")
    sources.validate_matrix()
    recovery = load("portfolio-smoke").load_recovery()
    if phase in SUCCESSORS:
        recovery.closure_source(ROOT, revision=SUCCESSORS[phase][2], allow_successor=False)
        successor_source_identity(sources)
    else:
        recovery.closure_source(ROOT)
    fixture = json.loads((ROOT / "deploy/tests/fixtures/portfolio-recovery-0023.json").read_text())
    if (fixture.get("format"), fixture["manifest"].get("revision"),
            len(fixture["manifest"]["tables"]), len(fixture["manifest"]["identity_state"])) != (3, "0023", 31, 24):
        raise ValueError("exact current31/24 fixture profile required")
    prior = preserved_archive()
    prior14 = preserved_phase14_archive() if phase in {15, 24, 27, 31, *METAL_PHASES} else None
    if suite != "all-security" and (archive.parent.is_symlink() or archive.parent.exists()):
        raise ValueError("exclusive new recovery archive directory must be absent")
    if fixture_tail:
        if phase in {31, *METAL_PHASES}:
            project = f"birja-dividend-recovery-phase{phase}-preflight-" + secrets.token_hex(8)
        else:
            project = "birja-p14-16-preflight" if phase == 14 else "birja-p15-01-preflight"
        run(["bash", "deploy/tests/test-db-config.sh"], cwd=ROOT,
            env={**env, "BIRJA_TEST_PROJECT": project}, check=True, timeout=300)
    return {"ok": True, "suite": suite, "phase": phase, "archive": str(archive), "tools": tools,
            "fixture_tail": "passed" if fixture_tail else "not-run-offline-diagnostic",
            "preserved_archive_sha256": prior, "preserved_phase14_archive_sha256": prior14,
            "path": env["PATH"]}


def security_commands():
    # Read the actual single-line critical command; never maintain a weaker copy.
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    critical = [line.strip()[5:] for line in ci.splitlines()
                if line.strip().startswith("run: uv run coverage report --include=")]
    if len(critical) != 1 or not critical[0].endswith(" --fail-under=100"):
        raise ValueError("exact CI critical coverage command required")
    commands = [("backend", shlex.split(c)) for c in (
        "uv run ruff check .", "uv run ruff format --check .", "uv run mypy app",
        "uv run pytest --cov=app --cov-branch --cov-fail-under=80", critical[0], "uv run pip-audit")]
    commands += [("frontend", shlex.split(c)) for c in (
        "npm run lint", "npm run typecheck", "npx prettier --check .",
        "npm run test -- --coverage", "npm run build", "node --test ../deploy/tests/test-frontend-audit.mjs",
        "node ../deploy/audit-frontend.mjs")]
    commands += [(".", ["python3", "deploy/tests/run-stock-browser.py"])]
    for target, tag, context in (("test-builder", "birja-backend-test:ci", "backend"),
                                 ("runtime", "birja-backend-runtime:ci", "backend"),
                                 ("toolchain", "birja-node-toolchain:ci", "frontend")):
        commands.append((".", ["docker", "build", "--target", target, "-t", tag, context]))
    commands += [(".", ["docker", "pull", "--platform", "linux/amd64", SCANNER])]
    commands += [(".", ["docker", "run", "--rm", "--network", "host", "birja-backend-test:ci", "pytest", "tests/test_smoke.py", "-q"]),
                 (".", ["python3", "deploy/scan-images.py", "--output", "image-reports",
                        "--runtime", "birja-backend-runtime:ci", "--builder", "birja-backend-test:ci",
                        "--postgres", "birja-postgres:18.7-openssl-4.0.4-r0",
                        "--redis", "birja-redis:8.10.3-openssl-4.0.4-r0", "--node", "birja-node-toolchain:ci"])]
    # The CI image/ops contract gates remain part of the whole security graph.
    commands[-1:-1] = [(".", ["python3", "deploy/tests/" + name + ".py"]) for name in (
        "test-image-contracts", "test-ci-ops", "test-portfolio-browser-contracts",
        "test-portfolio-validation-contracts")]
    commands[-1:-1] = [(".", shlex.split(command)) for command in (
        "bash deploy/tests/test-backup.sh", "bash deploy/tests/test-deploy-compatibility.sh",
        "python3 deploy/tests/test-selected-cutover-contracts.py", "bash deploy/tests/test-restore-safety.sh",
        "bash deploy/tests/test-db-config.sh", "python3 deploy/tests/test-deploy-prerequisites.py",
        "python3 deploy/tests/test-datastore-bindings.py", "bash deploy/tests/test-reexec.sh",
        "bash deploy/tests/test-rollback-target.sh", "bash deploy/tests/test-app-services.sh",
        "bash deploy/tests/test-smoke-ports.sh", "bash deploy/tests/test-smoke-trading.sh",
        "bash deploy/check-nginx-config.sh", "python3 deploy/tests/test-stock-recovery-contracts.py --postgres",
        "docker build --target test-builder -t birja-backend-test:phase05-07 backend",
        "python3 deploy/tests/test-dev-bootstrap.py --image birja-backend-test:phase05-07")]
    return commands


def execute_security(run=subprocess.run):
    env = environment()
    frozen = security_sources()
    # Refuse to adopt somebody else's running test stack; cleanup is ours only.
    existing = run(STACK + ["ps", "-q"], cwd=ROOT, env=env, capture_output=True, check=True)
    if existing.stdout.strip():
        raise ValueError("refuse preexisting test stack")
    try:
        run(["bash", "deploy/datastores/build.sh"], cwd=ROOT, env=env, check=True)
        run(STACK + ["up", "--no-build", "-d", "--wait"], cwd=ROOT, env=env, check=True)
        for directory, argv in security_commands():
            if security_sources() != frozen:
                raise ValueError("security campaign source changed")
            if argv[:2] == ["python3", "deploy/scan-images.py"]:
                argv = argv.copy()
                for flag in ("--runtime", "--builder", "--postgres", "--redis", "--node"):
                    index = argv.index(flag) + 1
                    argv[index] = run(["docker", "image", "inspect", argv[index], "--format", "{{.Id}}"],
                        cwd=ROOT, env=env, capture_output=True, check=True).stdout.decode().strip()
            try:
                run(argv, cwd=ROOT / directory, env=env, check=True)
            finally:
                if security_sources() != frozen:
                    raise ValueError("security campaign source changed")
    finally:
        run(STACK + ["down", "-v"], cwd=ROOT, env=env, check=True)


@contextmanager
def source_directory(path):
    """Open every directory component without following a root/ancestor link."""
    descriptor = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in Path(path).absolute().parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ValueError('source directory disappeared or symlink refused') from exc
    finally:
        os.close(descriptor)


def source_identity(value):
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
            value.st_mtime_ns, value.st_ctime_ns)


def source_bytes(name, *, optional=False, allow_link=True):
    path = ROOT / name
    if Path(name).is_absolute() or '..' in Path(name).parts:
        raise ValueError('source inventory escapes checkout')
    try:
        with source_directory(path.parent) as directory:
            before = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if stat.S_ISLNK(before.st_mode):
                if not allow_link:
                    raise ValueError('source ignore metadata symlink refused')
                target = os.readlink(path.name, dir_fd=directory)
                # Inspect only metadata of a finite in-root regular leaf target.
                # Never read through the link, including its target ancestors.
                destination = Path(os.path.abspath(path.parent / target))
                if not destination.is_relative_to(ROOT):
                    raise ValueError('source symlink escapes checkout')
                with source_directory(destination.parent) as target_directory:
                    target_stat = os.stat(destination.name, dir_fd=target_directory,
                                          follow_symlinks=False)
                    if not stat.S_ISREG(target_stat.st_mode):
                        raise ValueError('source leaf symlink requires regular in-root target')
                    with source_directory(destination.parent) as target_current:
                        if source_identity(os.fstat(target_current)) != source_identity(os.fstat(target_directory)):
                            raise ValueError('source link target directory changed')
                data = b'symlink\0' + os.fsencode(target)
            else:
                descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                     dir_fd=directory)
                with os.fdopen(descriptor, 'rb') as stream:
                    opened = os.fstat(stream.fileno())
                    if not stat.S_ISREG(opened.st_mode) or source_identity(opened) != source_identity(before):
                        raise ValueError('source inventory changed or is not a regular file')
                    data = stream.read()
                    if source_identity(os.fstat(stream.fileno())) != source_identity(opened):
                        raise ValueError('source changed while reading')
            after = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if source_identity(before) != source_identity(after):
                raise ValueError('source changed while reading')
            # Reopen the pathname to detect replacement after opening an ancestor.
            with source_directory(path.parent) as current:
                if source_identity(os.fstat(current)) != source_identity(os.fstat(directory)):
                    raise ValueError('source directory changed while reading')
            return data
    except FileNotFoundError as exc:
        if optional:
            return None
        raise ValueError('source inventory disappeared') from exc
    except OSError as exc:
        raise ValueError('source inventory disappeared or unsafe symlink/type') from exc


def security_sources():
    # Ignore credential files using the repository's normal ignore rules, but
    # bind additions/renames as well as tracked edits. Never follow a source
    # symlink outside the checkout or read its target as a secret.
    with source_directory(ROOT) as root_directory:
        identity = source_identity(os.fstat(root_directory))
        excluded = source_bytes('.git/info/exclude', optional=True, allow_link=False)
        env = {**environment(), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        raw = subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-c",
            "core.excludesfile=/dev/null", "ls-files", "--cached", "--others", "--exclude-standard",
            "-z", "--", *SOURCE_SCOPES], cwd=ROOT, env=env)
    names = {os.fsdecode(name) for name in raw.split(b"\0") if name}
    if excluded is not None:
        names.add(".git/info/exclude")
    result = {}
    for name in sorted(names):
        data = source_bytes(name, allow_link=name != '.git/info/exclude')
        result[name] = hashlib.sha256(data).hexdigest()
    with source_directory(ROOT) as current:
        if source_identity(os.fstat(current)) != identity:
            raise ValueError('source root changed during inventory')
    if source_bytes('.git/info/exclude', optional=True, allow_link=False) != excluded:
        raise ValueError('source ignore metadata changed during inventory')
    return result


def campaign_files(recovery, *, successor=False, phase=21):
    version = SUCCESSORS[phase][1] if successor else 4
    payload = getattr(recovery, "PORTFOLIO_PAYLOAD_V" + str(version))
    files = recovery.CORE + recovery.UNITS + payload
    if successor and phase in {27, 31, *METAL_PHASES}:
        files.append(recovery.SUCCESSOR_COMPOSE)
    return files


def campaign_sources(ops, *, successor=False, phase=21):
    names = campaign_files(ops.r, successor=successor, phase=phase)
    # Complete current application input, separate from fixed retained sources.
    tracked = subprocess.check_output(["git", "ls-files", "backend", "deploy", "docker-compose.ops-test.yml"], cwd=ROOT).decode().splitlines()
    return {name: ops.r.digest(ROOT / name) for name in sorted(set(names + tracked))}


def successor_source_identity(sources):
    """Bind the complete clean Git checkout and the actual backend build input."""
    if sources.git("status", "--porcelain", "--untracked-files=all").strip():
        raise ValueError("successor recovery source must be a clean checkout")
    commit = sources.git("rev-parse", "HEAD").decode().strip()
    tree = sources.git("rev-parse", commit + "^{tree}").decode().strip()
    app_tree = sources.git("rev-parse", commit + ":backend/app").decode().strip()
    context = hashlib.sha256(sources.git("archive", commit, "backend")).hexdigest()
    return {"tested_source": commit, "tested_tree": tree, "app_tree": app_tree,
            "context_sha256": context}


def require_successor_image(binding, identity):
    if (binding.get("source_commit") != identity["tested_source"]
            or binding.get("app_tree") != identity["app_tree"]
            or binding.get("context_sha256") != identity["context_sha256"]
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", binding.get("id", ""))
            or any(not re.fullmatch(r"[0-9a-f]{64}", binding.get(name, ""))
                   for name in ("config_sha256", "rootfs_sha256"))):
        raise ValueError("Campaign image does not match the tested source")


def locked_bond_inputs():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "backend/uv.lock", "frontend/package-lock.json", "deploy/datastores/Dockerfile",
                "docker-compose.prod.yml",
                ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json",
            )}


def locked_metal_inputs():
    metal = ".planning/phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION-INPUTS.json"
    return locked_bond_inputs() | {metal: hashlib.sha256((ROOT / metal).read_bytes()).hexdigest()}


def hosted_bond_run(identity):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return None
    run = os.environ.get("GITHUB_RUN_ID", "")
    event = os.environ.get("GITHUB_EVENT_NAME")
    if (not re.fullmatch(r"[1-9][0-9]{0,19}", run)
            or os.environ.get("GITHUB_SHA") != identity["tested_source"]
            or event not in {"pull_request", "push"}):
        raise ValueError("hosted qualification requires the exact GitHub checkout and run")
    return {"run_id": int(run), "source": identity["tested_source"], "event": event, "job": "ops"}


def validate_bond_evidence(proof, expected):
    required = {
        "predecessor", "successor", "datastore_images", "datastore_copy", "migrations", "settled",
        "input_categories_admitted", "orders_before_settlement", "release_pointer_sha256", "authority",
        "original_recovered_before_writer", "rejected_stale_copy", "rejected_unowned_lock",
        "rejected_mismatched_activation", "prior_runtime_refused", "resume_same_candidate",
    }
    if (set(proof) != required or proof["release_pointer_sha256"] != expected
            or proof["migrations"] != ["0029", "0030", "0031"]
            or proof["input_categories_admitted"] != 2 or proof["orders_before_settlement"] != 7
            or proof["settled"] != {"stage": "settled", "revision": "0031", "payments": 3,
                                    "daily_observations": 1, "cash_delta": "2043.94"}
            or any(proof[key] is not True for key in
                   ("original_recovered_before_writer", "rejected_stale_copy", "rejected_unowned_lock",
                    "rejected_mismatched_activation", "prior_runtime_refused", "resume_same_candidate"))):
        raise ValueError("complete bond witness required")
    datastore_images = run_path(ROOT / "deploy/datastore-bindings.py")["images"]()
    if proof["datastore_images"] != datastore_images or set(proof["datastore_copy"]) != {"pgdata", "redisdata"}:
        raise ValueError("exact datastore image and copy evidence required")
    if (proof["successor"]["archive_sha256"] != expected
            or proof["predecessor"]["archive_sha256"] == expected
            or proof["successor"]["snapshot_id"] == proof["predecessor"]["snapshot_id"]
            or len({proof[k][name] for k in ("predecessor", "successor") for name in ("postgres", "redis")}) != 4
            or proof["successor"]["replay"] != {"stage": "replay", "revision": "0031",
                                                "fills_replayed": 7, "payments_replayed": 3}):
        raise ValueError("same-archive successor and independent predecessor restores required")
    snapshot_keys = {"archive_sha256", "snapshot_id", "manifest_sha256", "dump_sha256", "postgres", "redis"}
    for role, extra in (("predecessor", set()), ("successor", {"replay"})):
        if (set(proof[role]) != snapshot_keys | extra
                or any(not re.fullmatch(r"[a-f0-9]{64}", proof[role][key]) for key in snapshot_keys)):
            raise ValueError("invalid encrypted snapshot evidence")
    if (len(proof["authority"]) != 3 or any(not re.fullmatch(r"[a-f0-9]{64}", s) for s in proof["authority"])
            or any(set(entry) != {"files", "sha256"} or type(entry["files"]) is not int or entry["files"] < 1
                   or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])
                   for entry in proof["datastore_copy"].values())):
        raise ValueError("invalid authority or frozen byte evidence")


def validate_metal_evidence(proof, expected, source_binding, images, *, target="0033"):
    """Verify the measured upgrade graph and its separate encrypted snapshot."""
    if (set(proof) != {"archive_sha256", "source", "0031_through_0032", "direct_0032",
                       "cold_restore", "tls_fresh", "retained0031", "cutover"}
            or proof["archive_sha256"] != expected or proof["source"] != source_binding):
        raise ValueError("exact current metals witness required")
    retained = proof["retained0031"]
    if (set(retained) != {"source", "profile", "archive_sha256"}
            or retained["profile"] != "deploy-recovery-v11"
            or retained["source"] != images["portfolio0031"]["source_commit"]
            or retained["archive_sha256"] == expected
            or not re.fullmatch(r"[a-f0-9]{64}", retained["archive_sha256"])):
        raise ValueError("separate exact retained 0031 toolkit required")
    if proof["cutover"] != metal_cutover_contract(target=target):
        raise ValueError("exact metals controller and retained rollback rehearsal required")
    cold = proof["cold_restore"]
    if (set(cold) != {"archive_sha256", "snapshot_id", "manifest_sha256", "dump_sha256",
                      "canonical_sha256", "authority", "database_tables", "identity_sequences",
                      "quarantine_regranted", "replay"}
            or cold["archive_sha256"] != expected or cold["snapshot_id"] == expected
            or any(not re.fullmatch(r"[a-f0-9]{64}", cold[key]) for key in
                   ("snapshot_id", "manifest_sha256", "dump_sha256", "canonical_sha256"))
            or cold["database_tables"] != 55 or cold["identity_sequences"] != 36
            or cold["quarantine_regranted"] is not True):
        raise ValueError("exact encrypted metals snapshot evidence required")
    replay = cold["replay"]
    if (set(replay) != {"preserved_originals", "private_views_sha256", "additional_ledger_effects"}
            or type(replay["additional_ledger_effects"]) is not int or replay["additional_ledger_effects"] != 0
            or replay["preserved_originals"] != 3
            or not re.fullmatch(r"[a-f0-9]{64}", replay["private_views_sha256"])):
        raise ValueError("complete private replay evidence required")
    authority = cold["authority"]
    if (set(authority) != {"catalogue", "acl", "defaults"}
            or any(not re.fullmatch(r"[a-f0-9]{64}", sha) for sha in authority.values())
            or proof["tls_fresh"] != authority):
        raise ValueError("cold/fresh/upgraded metals TLS authority differs")
    for label, revisions in (("0031_through_0032", ["0031", "0032", "0033"]),
                             ("direct_0032", ["0032", "0033"])):
        if target == "0034":
            revisions.append(target)
        lane = proof[label]
        if (set(lane) != {"origin", "transitions", "inherited", "capture", "authority"}
                or lane["origin"] != revisions[0] or lane["authority"] != authority
                or [(item["input_revision"], item["revision"]) for item in lane["transitions"]]
                    != list(zip([None, *revisions[:-1]], revisions))):
            raise ValueError("complete populated metals upgrade lane required: " + label)
        if any(item["runtime"] != images[("current" if item["revision"] == target else "portfolio")
                                          + item["revision"]]
               for item in lane["transitions"]):
            raise ValueError("populated metals transition image differs: " + label)
        inherit = lane["inherited"]
        if (set(inherit) != {"tables", "sequences", "prior_assets", "metal_roster"}
                or not {"users", "accounts", "holdings", "trades", "metal_observations",
                        "metal_collection_slots", "metal_source_reviews", "metal_fill_facts",
                        "stock_dividend_payments", "bond_payment_receipts"} <= set(inherit["tables"])
                or any(set(table) != {"count", "sha256"} or type(table["count"]) is not int
                       or table["count"] < 0 or not re.fullmatch(r"[a-f0-9]{64}", table["sha256"])
                       for table in inherit["tables"].values())
                or any(inherit["tables"][name]["count"] < 1
                       for name in ("accounts", "trades", "metal_observations", "metal_fill_facts"))
                or not {"coins_id_seq", "trades_id_seq", "metal_observations_id_seq"} <= set(inherit["sequences"])
                or any(len(state) != 2 or type(state[0]) is not int or type(state[1]) is not bool
                       for state in inherit["sequences"].values())
                or not inherit["prior_assets"]
                or any(not re.fullmatch(r"[a-f0-9]{64}", sha) for sha in inherit["prior_assets"].values())
                or len(inherit["metal_roster"]) != 3
                or {symbol for _, symbol in inherit["metal_roster"]} != {"XAU", "XAG", "XPT"}):
            raise ValueError("measured inherited ledger and sequence state required: " + label)
        capture = lane["capture"]
        if (set(capture) != {"new_metal_daily_rows", "frozen_metal_daily_rows",
                            "rows_sha256", "portfolio_sha256"}
                or capture["new_metal_daily_rows"] != 4 or capture["frozen_metal_daily_rows"] != 1
                or any(not re.fullmatch(r"[a-f0-9]{64}", capture[key]) for key in
                       ("rows_sha256", "portfolio_sha256"))):
            raise ValueError("measured typed daily capture required: " + label)
    if replay["private_views_sha256"] != proof["direct_0032"]["capture"]["portfolio_sha256"]:
        raise ValueError("private replay does not match the direct 0032 lane")


def preserved_archive():
    """A fresh CI host may lack prior proof; existing proof is never replaced."""
    if PRESERVED_ARCHIVE.is_symlink() or PRESERVED_ARCHIVE.parent.is_symlink():
        raise ValueError("preserved archive symlink")
    if not PRESERVED_ARCHIVE.exists():
        return None
    value = hashlib.sha256(PRESERVED_ARCHIVE.read_bytes()).hexdigest()
    if value != PRESERVED_SHA256:
        raise ValueError("preserved Phase13 archive changed")
    return value


def preserved_phase14_archive():
    if ARCHIVE.is_symlink() or ARCHIVE.parent.is_symlink():
        raise ValueError("preserved Phase14 archive symlink")
    if not ARCHIVE.exists():
        return None
    value = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
    if value != PHASE14_SHA256:
        raise ValueError("preserved Phase14 archive changed")
    return value


def write_status(path, value):
    """Publish complete private JSON atomically for concurrent status readers."""
    if path.is_symlink():
        raise ValueError("campaign status symlink refused")
    fd, temporary = tempfile.mkstemp(prefix=".status-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


def authenticate(ops, archive, expected, source, image_records=None, *, successor_identity=None, phase=21,
                 local_images=True):
    sources = ops.portfolio_sources()
    sources.verify_archive_binding(archive, expected)
    successor = successor_identity is not None
    if successor and successor_identity != successor_source_identity(sources):
        raise ValueError("tested successor commit/tree changed")
    if source != {name: ops.r.digest(ROOT / name) for name in source}:
        raise ValueError("current campaign source changed")
    with tarfile.open(archive, "r:") as retained:
        inventory = json.load(retained.extractfile("INVENTORY.json"))
        payload = inventory.get("portfolio_payload", {})
        profile = SUCCESSORS[phase][:3] if successor else ("deploy-recovery-v5", 4, "0024")
        if (inventory.get("recovery_profile"), payload.get("version"), payload.get("revision")) != profile:
            raise ValueError("current campaign requires successor inventory")
        if (successor and phase in {31, *METAL_PHASES}
                and inventory.get("tested_source") != successor_identity["tested_source"]):
            raise ValueError("recovery archive must identify the tested release commit")
        if successor and phase in {27, 31, *METAL_PHASES} and not ops.r.successor_postgres(inventory):
            raise ValueError("campaign requires the exact patched PostgreSQL restore image")
        if successor and phase in METAL_PHASES:
            paths = campaign_files(ops.r, successor=True, phase=phase)
            if inventory["source_binding"] != ops.r.verified_metal_checkout(ROOT, paths):
                raise ValueError("metals archive does not match the frozen checkout")
        for name in campaign_files(ops.r, successor=successor, phase=phase):
            if retained.extractfile(name).read() != (ROOT / name).read_bytes():
                raise ValueError("packaged/current source substitution")
        for name, digest in ops.r.retained_closure_sources(profile[1]).items():
            if ops.r.sha_bytes(retained.extractfile(name).read()) != "sha256:" + digest:
                raise ValueError("fixed retained payload substitution")
    sources.validate_matrix()
    records = {p.name: p for p in archive.parent.glob("*-image-binding.json")}
    if image_records is not None:
        if any(name not in records or ops.r.digest(records[name]) != sha
               for name, sha in image_records.items()):
            raise ValueError("recorded campaign image identity disappeared/changed")
    for record in records.values():
        ops.r.private(record)
        binding = json.loads(record.read_text())
        if local_images:
            inspect = json.loads(ops.r.call(["docker", "image", "inspect", binding["id"]]))
            sources.verify_image(binding, inspect)
        if image_records is not None:
            image_records[record.name] = ops.r.digest(record)
    if local_images:
        load("portfolio-smoke").authenticate_campaign_images(archive, expected,
            inspect_image=lambda ref: json.loads(ops.r.call(["docker", "image", "inspect", ref])))
    if successor:
        current_record = records.get("current" + profile[2] + "-image-binding.json")
        if current_record is None:
            raise ValueError("authenticated current successor image record required")
        require_successor_image(json.loads(current_record.read_text()), successor_identity)


def execute_serial(operations, guard, stages):
    if set(operations) != set(stages):
        raise ValueError("missing or unrecognized recovery stage")
    results = {}
    guard()
    for name in stages:
        try:
            results[name] = operations[name]()
        finally:
            guard()
    return results


def execute_stages(operations, guard, *, stages=STAGES):
    results = execute_serial(operations, guard, stages)
    authorities = [results[name] for name in (stages[2], "tls-upgraded", "tls-fresh")]
    if (any(not isinstance(value, (tuple, list)) or len(value) != 3
            or any(not isinstance(part, str) or not re.fullmatch(r"[0-9a-f]{64}", part)
                   for part in value) for value in authorities)
            or not (authorities[0] == authorities[1] == authorities[2])):
        raise ValueError("cold/fresh/upgraded TLS authority differs or missing exact triple")


def recovery_operations(ops, archive, expected):
    smoke = load("portfolio-smoke")

    def retained():
        ops.roundtrip(archive)
        # Complete immutable0017 is a real source/image/TLS lane, never HEAD.
        smoke.run(archive=archive, archive_sha=expected, revision="0017", cold=True)
        smoke.run(archive=archive, archive_sha=expected, revision="0020", cold=True)

    def tls(fresh):
        # Preserve every legacy transport/role refusal before current authority.
        ops.tls(fresh_bootstrap=fresh)
        legacy = None if fresh else smoke.run(archive=archive, archive_sha=expected,
            revision="0023", upgraded_bootstrap=True, upgraded_from="0014")
        current = smoke.run(archive=archive, archive_sha=expected, revision="0023",
                         fresh_bootstrap=fresh, upgraded_bootstrap=not fresh)
        if not fresh and legacy != current:
            raise ValueError("legacy14/current20 upgraded TLS authority differs")
        return current

    def roles():
        ops.roles()
        smoke.run(archive=archive, archive_sha=expected, revision="0023")

    def rollback():
        subprocess.run(["bash", str(ROOT / "deploy/tests/test-rollback-db-security.sh"),
            "--recovery-bundle", str(archive)], cwd=ROOT, env=environment(), check=True)
        # New-schema unsupported old writers must refuse against an actual
        # current server using the authenticated immutable0017 image/consumer.
        smoke.run(archive=archive, archive_sha=expected, revision="0023")

    return {
        "image-transition": ops.image_transition,
        "retained-roundtrip": retained,
        "current0023-cold": lambda: smoke.run(archive=archive, archive_sha=expected,
                                               revision="0023", cold=True),
        "roles": roles,
        "tls-upgraded": lambda: tls(False),
        "tls-fresh": lambda: tls(True),
        "selected-rollback": rollback,
    }


def dividend_replay(ops, archive):
    # Use the same checked release's installed producer/verifier for the
    # paid original and correction. The owned test stack is independent
    # of the preceding encrypted cutover probe.
    env = environment()
    with ops.installed_recovery(archive) as installed:
        rendered = subprocess.check_output(
            STACK + ["config", "--format", "json"], cwd=ROOT, env=env, timeout=30,
        )
        config = json.loads(rendered)
        config.pop("name", None)
        # Rendered Compose retains the original explicit default network name.
        # Give the unique project a new bridge for its loopback publications.
        config["networks"] = {"default": {}}
        approved_images = run_path(ROOT / "deploy/datastore-bindings.py")["images"]()
        for service in ("postgres", "redis"):
            definition = config["services"][service]
            image = subprocess.check_output(
                ["docker", "image", "inspect", "--platform", "linux/amd64", "--format", "{{.Id}}", definition["image"]],
                env=env, text=True, timeout=30,
            ).strip()
            if image != approved_images[service]:
                raise ValueError("exact dividend recovery release image required")
            definition["image"] = image
            definition.pop("build", None)
            [port] = definition["ports"]
            if port["host_ip"] != "127.0.0.1":
                raise ValueError("isolated dividend recovery requires loopback ports")
            port["published"] = "0"
        spec = installed.root / "dividend-replay-compose.json"
        spec.write_text(json.dumps(config))
        spec.chmod(0o600)
        project = "birja-dividend-recovery-" + installed.root.name.rsplit("-", 1)[-1].lower()
        stack = ["docker", "compose", "--env-file", "/dev/null", "-p", project, "-f", str(spec)]
        if subprocess.check_output(stack + ["ps", "-aq"], cwd=ROOT, env=env, timeout=30).strip():
            raise ValueError("owned dividend recovery project must be absent")
        for kind in ("network", "volume"):
            if subprocess.check_output(
                ["docker", kind, "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"],
                cwd=ROOT, env=env, timeout=30,
            ).strip():
                raise ValueError("owned dividend recovery project resources must be absent")
        try:
            subprocess.run(stack + ["up", "-d", "--wait"], cwd=ROOT, env=env, check=True, timeout=300)

            def port(service, target):
                value = subprocess.check_output(
                    stack + ["port", service, target], cwd=ROOT, env=env, timeout=30,
                ).decode().strip()
                if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", value):
                    raise ValueError("exact dividend recovery loopback address required")
                return value

            postgres = port("postgres", "5432")
            redis = port("redis", "6379")
            subprocess.run(
                [str(ROOT / "backend/.venv/bin/python"), "-m", "pytest", "-q",
                 "tests/test_dividend_launch_recovery.py"],
                cwd=ROOT / "backend", env={
                    **env,
                    "TEST_DATABASE_URL": f"postgresql+asyncpg://birja_test:test@{postgres}/birja_test",
                    "TEST_REDIS_URL": f"redis://:test@{redis}/0",
                    "BIRJA_DIVIDEND_TEST_RECOVERY_ROOT": str(installed.release),
                    "BIRJA_DIVIDEND_TEST_PROJECT": project,
                    "BIRJA_DIVIDEND_TEST_COMPOSE": str(spec),
                },
                check=True, timeout=300,
            )
        finally:
            subprocess.run(stack + ["down", "-v"], cwd=ROOT, env=env, check=True, timeout=120)
    print("dividend_launch_restored_replay_exact=true", flush=True)


def successor_recovery_operations(ops, archive, expected, *, phase=21):
    smoke = load("portfolio-smoke")
    profile, _, revision, _ = SUCCESSORS[phase]

    def predecessor():
        with tempfile.TemporaryDirectory(prefix="birja-retained-predecessor-build-") as tmp:
            return ops.portfolio_sources().build_retained_image(
                Path(tmp) / "source", archive=archive, archive_sha=expected, lane=PREDECESSOR_LANES[phase],
            )

    def catalog(lane, *, requires=(), authority=False):
        if lane in {"cold", "upgraded", "rollback"}:
            if phase in PREDECESSOR_LANES:
                predecessor()
            else:
                smoke.build_current_runtime(
                    ops.portfolio_sources(), environment(), archive=archive, archive_sha=expected,
                    revision="0023", predecessor=True,
                )
        result = subprocess.run(
            ["bash", str(ROOT / "deploy/tests/test-stock-catalog-finance-recovery.sh"),
             "--lane", lane, "--archive", str(archive), "--sha256", expected,
             *(["--revision", revision] if phase in PREDECESSOR_LANES else [])],
            cwd=ROOT, env=environment(), capture_output=True, timeout=900,
        )
        if result.returncode:
            raise ValueError("owned catalog recovery failed: " + lane + "\n"
                             + result.stderr.decode()[-2000:])
        output = result.stdout.decode().splitlines()
        if any(line not in output for line in requires):
            raise ValueError("missing measured catalog result: " + lane)
        print("\n".join(output), flush=True)
        if authority:
            reports = [line.removeprefix("catalog_authority=") for line in output
                       if line.startswith("catalog_authority=")]
            if len(reports) != 1 or "catalog_runtime_verified_tls=true" not in output:
                raise ValueError("missing measured restricted TLS authority: " + lane)
            return json.loads(reports[0])

    def cold():
        if phase == 31:
            image = json.loads(ops.r.private(archive.parent / "current0031-image-binding.json").read_text())
            proof = ops.bond_recovery_campaign(archive, expected, image, predecessor())
            validate_bond_evidence(proof, expected)
            write_status(archive.parent / "bond-evidence.json", proof)
            dividend_replay(ops, archive)
            print("cold_encrypted_0031_exact=true fresh_restore_server=true", flush=True)
            return proof["authority"]
        result = catalog(
            "cold", requires=(f"cold_encrypted_{revision}_exact=true fresh_restore_server=true",
                              *(("daily_value_upgrade_empty=true", "daily_value_capture_exact=true",
                                 "daily_value_restored_owner_reads_exact=true") if phase in PREDECESSOR_LANES else ())),
            authority=True,
        )
        if phase == 27:
            dividend_replay(ops, archive)
        return result

    def retained():
        ops.roundtrip(archive)
        for revision in ("0017", "0020"):
            smoke.run(archive=archive, archive_sha=expected, revision=revision, cold=True,
                      recovery_profile=profile)
        catalog("retained0025", requires=("retained_0025_exact=true",))

    def roles():
        ops.roles()
        catalog("roles", requires=("catalog_runtime_verified_tls=true",))

    def tls(fresh):
        ops.tls(fresh_bootstrap=fresh)
        return catalog("fresh" if fresh else "upgraded", authority=True)

    def rollback():
        subprocess.run(["bash", str(ROOT / "deploy/tests/test-rollback-db-security.sh"),
                        "--recovery-bundle", str(archive)], cwd=ROOT,
                       env=environment(), check=True)
        if phase == 31:
            proof = json.loads(ops.r.private(archive.parent / "bond-evidence.json").read_text())
            validate_bond_evidence(proof, expected)
            print("prewrite_predecessor_restarted=true original_volume_and_ledger_exact=true", flush=True)
            print("postwrite_0031_restarted=true candidate_volume_and_receipts_exact=true "
                  "predecessor_on_0031_refused=true", flush=True)
            return
        catalog("rollback", requires=(
            "prewrite_predecessor_restarted=true original_volume_and_ledger_exact=true",
            f"postwrite_{revision}_restarted=true candidate_volume_and_receipts_exact=true predecessor_on_{revision}_refused=true",
            *(("daily_value_predecessor_refused=true",) if phase == 24 else ()),
            *(("dividend_launch_predecessor_refused=true",) if phase == 27 else ()),
        ))

    return {
        "image-transition": ops.image_transition,
        "retained-roundtrip": retained,
        "current" + revision + "-cold": cold,
        "roles": roles,
        "tls-upgraded": lambda: tls(False),
        "tls-fresh": lambda: tls(True),
        "selected-rollback": rollback,
    }


def execute_current_stage(operations, guard):
    guard()
    try:
        authority = operations["current0023-cold"]()
    finally:
        guard()
    if (not isinstance(authority, (tuple, list)) or len(authority) != 3
            or any(not isinstance(part, str) or not re.fullmatch(r"[0-9a-f]{64}", part)
                   for part in authority)):
        raise ValueError("current cold authority missing exact triple")
    return authority


METAL_CUTOVER_CASES = (
    "RequestContracts.test_predecessor_retained_hba_requires_exact_current_images",
    "RequestContracts.test_preflight_refuses_unapproved_host_before_transport",
    "RequestContracts.test_candidate_config_uses_a_separate_network_and_pinned_volume_pair",
    "AdmissionContracts.test_candidate_migration_applies_reviewed_role_bootstrap",
    "AdmissionContracts.test_daytime_admission_spends_one_host_claim_before_collection",
    "ControllerContracts.test_selected_route_rolls_back_before_intent_and_preserves_writes_after_intent",
    "ControllerContracts.test_maintenance_deadline_stops_the_owned_child",
    "ControllerContracts.test_completed_cutover_reports_fresh_readiness",
)
STOCK_CUTOVER_CASES = METAL_CUTOVER_CASES + (
    "RequestContracts.test_stock_cutover_requires_serving_metals_and_can_start_at_any_hour",
    "AdmissionContracts.test_stock_cutover_uses_existing_metal_marks",
)
RETAINED_ROLLBACK_MEASUREMENTS = (
    "offline_rollback_missing_admission_rejected=true",
    "missing_admission_mutation_calls=0",
    "old_image_rollback_same_installed_recovery=true",
    "revision_0008_preserved=true",
)


def metal_cutover_contract(*, target="0033"):
    sources = ("deploy/bond-release-stage.py", "deploy/metal-release-stage.py",
               "deploy/tests/test-metal-cutover-contracts.py", "deploy/tests/test-rollback-db-security.sh")
    return {"sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources},
            "metals_controller_cases": list(STOCK_CUTOVER_CASES if target == "0034" else METAL_CUTOVER_CASES),
            "retained_docker_rollback": list(RETAINED_ROLLBACK_MEASUREMENTS)}


def metal_recovery_operations(ops, archive, expected, retained_archive, campaign, proof):
    direct = None

    def through():
        proof["0031_through_0032"] = campaign.lane("0031")[3]

    def native():
        nonlocal direct
        direct = campaign.lane("0032")
        proof["direct_0032"] = direct[3]

    def cold():
        proof["cold_restore"] = campaign.cold_and_replay(direct)

    def fresh():
        ops.tls(fresh_bootstrap=True)
        proof["tls_fresh"] = campaign.fresh_authority()

    def retained():
        try:
            ops.roundtrip(retained_archive)
        finally:
            ops.bind_source_archive(archive, expected)

    def rollback():
        legacy = subprocess.run(["bash", "deploy/tests/test-rollback-db-security.sh", "--recovery-bundle",
                                 str(retained_archive)], cwd=ROOT, env=environment(), check=True,
                                stdout=subprocess.PIPE, timeout=1200).stdout.decode()
        print(legacy, end="", flush=True)
        if not set(RETAINED_ROLLBACK_MEASUREMENTS) <= set(legacy.split()):
            raise ValueError("retained Docker rollback measurements missing")
        cases = STOCK_CUTOVER_CASES if campaign.target == "0034" else METAL_CUTOVER_CASES
        subprocess.run(["python3", "deploy/tests/test-metal-cutover-contracts.py", *cases],
                       cwd=ROOT, env=environment(), check=True, timeout=120)
        proof["cutover"] = metal_cutover_contract(target=campaign.target)

    return {
        "image-transition": ops.image_transition,
        "retained-roundtrip": retained,
        "populated0031-upgrade": through,
        "native0032-upgrade": native,
        "current" + campaign.target + "-cold": cold,
        "roles": ops.roles,
        "tls-upgraded": lambda: ops.tls(fresh_bootstrap=False),
        "tls-fresh": fresh,
        "selected-rollback": rollback,
    }


def metal_image_bindings(recovery, directory, *, target="0033"):
    names = ("current" + target, "portfolio0031", "portfolio0032")
    if target == "0034":
        names += ("portfolio0033",)
    return {name: json.loads(recovery.private(directory / (name + "-image-binding.json")).read_text())
            for name in names}


def execute_recovery(*, phase=14, suite="recovery"):
    archive = validate_selection(suite, phase)
    if suite == "all-security":
        raise ValueError("explicit recovery suite required")
    ops = load("ops-fixtures")
    successor = suite == "recovery-successor"
    identity = successor_source_identity(ops.portfolio_sources()) if successor else None
    prior_archive = preserved_archive()
    prior14 = preserved_phase14_archive() if phase in {15, *SUCCESSORS} else None
    # Exclusive directory ownership prevents silently reusing an earlier run.
    archive.parent.mkdir(mode=0o700)
    ops.r.private(archive.parent, True)
    profile, payload, revision, successor_stages = SUCCESSORS[phase] if successor else (
        "deploy-recovery-v5", 4, "0024", None,
    )
    if successor:
        ops.package_current_archive(archive, successor=True, phase=phase)
    else:
        ops.package_current_archive(archive)
    expected = ops.r.digest(archive)
    inventory = ops.r.bundle_verify(archive, expected, required_profile=profile)
    source = campaign_sources(ops, successor=successor, phase=phase)
    image_records = {}
    ops.bind_source_archive(archive, expected)
    full = suite != "recovery-current"
    stages = successor_stages if successor else STAGES if full else ("current0023-cold",)
    status = {"ok": False, "phase": phase, "suite": suite,
              "archive": str(archive), "archive_sha256": expected, "stages": {},
              "whole7": False, "same_archive_final_ci": False}
    status_path = archive.parent / "status.json"
    retained_archive = archive.parent / "retained-0031" / archive.name
    if successor:
        status.update(identity, recovery_profile=profile, payload_version=payload, revision=revision,
                      stage_order=list(stages))
    if phase == 31:
        status.update(hosted=hosted_bond_run(identity), locked_inputs=locked_bond_inputs())
    if phase in METAL_PHASES:
        status.update(hosted=hosted_bond_run(identity), locked_inputs=locked_metal_inputs())
    def save_status():
        write_status(status_path, status)
    def recorded(name):
        def execute():
            status["current_stage"] = name
            save_status()
            result = operations[name]()
            status["stages"][name] = "operation-returned"
            return result
        return execute
    def guard():
        if preserved_archive() != prior_archive:
            raise ValueError("preserved archive presence changed")
        if phase in {15, *SUCCESSORS} and preserved_phase14_archive() != prior14:
            raise ValueError("preserved Phase14 archive presence changed")
        if phase in METAL_PHASES:
            ops.portfolio_sources().verify_archive_binding(retained_archive, proof["retained0031"]["archive_sha256"])
        if successor:
            authenticate(ops, archive, expected, source, image_records, successor_identity=identity, phase=phase)
        else:
            authenticate(ops, archive, expected, source, image_records)
    fixtures = ExitStack()
    try:
        if phase in METAL_PHASES:
            campaign, binding = fixtures.enter_context(load("test-metal-recovery").staged_campaign(
                archive, expected, target=revision))
            historic = ops.package_retained_bond_archive(retained_archive, archive, expected)
            proof = {"archive_sha256": expected, "source": binding, "retained0031": historic}
            status["current_image"] = campaign.image
            require_successor_image(campaign.image, identity)
            operations = metal_recovery_operations(ops, archive, expected, retained_archive, campaign, proof)
        elif successor:
            operations = successor_recovery_operations(ops, archive, expected, phase=phase)
            smoke = load("portfolio-smoke")
            status["current_image"] = smoke.build_selected_runtime(
                ops.portfolio_sources(), environment(), revision=revision, archive=archive,
                archive_sha=expected)
            require_successor_image(status["current_image"], identity)
            if set(operations) != set(stages):
                raise ValueError("missing or unrecognized recovery stage")
        else:
            operations = recovery_operations(ops, archive, expected)
        selected = {name: recorded(name) for name in stages}
        if phase in METAL_PHASES:
            execute_serial(selected, guard, stages)
            validate_metal_evidence(proof, expected, inventory["source_binding"],
                                    metal_image_bindings(ops.r, archive.parent, target=revision),
                                    target=revision)
            evidence_path = archive.parent / "metal-evidence.json"
            write_status(evidence_path, proof)
            guard()
            status.update(metal_evidence_sha256=ops.r.digest(evidence_path),
                          encrypted_snapshot_id=proof["cold_restore"]["snapshot_id"],
                          image_bindings=image_records)
            fixtures.close()
            guard()
        elif full:
            execute_stages(selected, guard, stages=stages)
        else:
            status["authority"] = execute_current_stage(selected, guard)
        if phase in PREDECESSOR_LANES:
            lane = PREDECESSOR_LANES[phase]
            predecessor_digest = image_records.get(lane + "-image-binding.json")
            if predecessor_digest is None:
                raise ValueError("authenticated predecessor image record required: " + lane)
            status["predecessor_image_sha256"] = predecessor_digest
        if phase == 31:
            status["image_bindings"] = image_records
            status["bond_evidence_sha256"] = ops.r.digest(ops.r.private(archive.parent / "bond-evidence.json"))
        status["ok"] = True
        status["stages"] = dict.fromkeys(stages, "passed-authenticated")
        status["whole7"] = full and phase not in METAL_PHASES
        status["same_archive_final_ci"] = full
    finally:
        try:
            fixtures.close()
        finally:
            save_status()
    print(("same_archive_final_ci=true" if full else
           "recovery_current_component=true whole7=false same_archive_final_ci=false")
          + " sha256=" + expected, flush=True)


def verify_successor_receipt(archive, tested_source, *, phase=21, hosted_run_id=None):
    """Return the two staging digests only after rechecking the completed proof."""
    ops = load("ops-fixtures")
    identity = successor_source_identity(ops.portfolio_sources())
    if tested_source != identity["tested_source"]:
        raise ValueError("hosted source does not match the tested checkout")
    expected = ops.r.private(archive.with_suffix(archive.suffix + ".sha256")).read_text().strip()
    receipt_data = ops.r.private(archive.parent / "status.json").read_bytes()
    if len(receipt_data) > 1024 * 1024:
        raise ValueError("oversized campaign status")
    receipt = json.loads(receipt_data)
    profile, payload, revision, stages = SUCCESSORS[phase]
    required = {
        **identity, "archive": str(archive_for_phase(phase) if hosted_run_id is not None else archive),
        "archive_sha256": expected,
        "phase": phase, "suite": "recovery-successor", "recovery_profile": profile,
        "payload_version": payload, "revision": revision, "stage_order": list(stages),
        "stages": dict.fromkeys(stages, "passed-authenticated"),
        "current_stage": stages[-1],
    }
    if (any(receipt.get(name) != value for name, value in required.items())
            or receipt.get("whole7") is not (phase not in METAL_PHASES)
            or any(receipt.get(name) is not True for name in
                   ("ok", "same_archive_final_ci"))):
        raise ValueError("complete authenticated " + revision + " recovery receipt required")
    image = json.loads(ops.r.private(archive.parent / ("current" + revision + "-image-binding.json")).read_text())
    if receipt.get("current_image") != image:
        raise ValueError("receipt does not match the authenticated current successor image")
    if phase in PREDECESSOR_LANES:
        lane = PREDECESSOR_LANES[phase]
        record = archive.parent / (lane + "-image-binding.json")
        pinned = getattr(ops.portfolio_sources(), lane.upper())
        record_data = ops.r.private(record).read_bytes()
        retained_image = json.loads(record_data)
        require_successor_image(retained_image, {
            "tested_source": pinned["commit"], "app_tree": pinned["app_tree"],
            "context_sha256": pinned["archive_sha256"],
        })
        if receipt.get("predecessor_image_sha256") != hashlib.sha256(record_data).hexdigest():
            raise ValueError("receipt does not match the authenticated " + lane[-4:] + " predecessor image")
    inventory = ops.r.bundle_verify(archive, expected, required_profile=profile)
    if phase == 31:
        if receipt.get("locked_inputs") != locked_bond_inputs():
            raise ValueError("reviewed lockfiles or data inputs changed")
        if hosted_run_id is not None and receipt.get("hosted") != {
            "run_id": hosted_run_id, "source": tested_source, "event": "push", "job": "ops",
        }:
            raise ValueError("authentic main-run successor receipt required")
        proof = ops.r.private(archive.parent / "bond-evidence.json")
        if proof.stat().st_size > 65536 or receipt.get("bond_evidence_sha256") != ops.r.digest(proof):
            raise ValueError("bond witness evidence missing or changed")
        validate_bond_evidence(json.loads(proof.read_text()), expected)
        bindings = {path.name: ops.r.digest(ops.r.private(path))
                    for path in archive.parent.glob("*-image-binding.json")}
        if bindings != receipt.get("image_bindings"):
            raise ValueError("authenticated image binding inventory changed")
    if phase in METAL_PHASES:
        if receipt.get("locked_inputs") != locked_metal_inputs():
            raise ValueError("reviewed lockfiles or data inputs changed")
        hosted = ({"run_id": hosted_run_id, "source": tested_source, "event": "push", "job": "ops"}
                  if hosted_run_id is not None else hosted_bond_run(identity))
        if receipt.get("hosted") != hosted:
            raise ValueError("authentic hosted metals-preserving receipt required")
        evidence = ops.r.private(archive.parent / "metal-evidence.json")
        if evidence.stat().st_size > 65536 or receipt.get("metal_evidence_sha256") != ops.r.digest(evidence):
            raise ValueError("metals witness evidence missing or changed")
        proof = json.loads(evidence.read_text())
        images = metal_image_bindings(ops.r, archive.parent, target=revision)
        if receipt.get("encrypted_snapshot_id") != proof["cold_restore"]["snapshot_id"]:
            raise ValueError("receipt snapshot identity differs from measured restore")
        for retained in (("0031", "0032", "0033") if revision == "0034" else ("0031", "0032")):
            lane = "portfolio" + retained
            pin = getattr(ops.portfolio_sources(), lane.upper())
            require_successor_image(images[lane], {"tested_source": pin["commit"], "app_tree": pin["app_tree"],
                                                   "context_sha256": pin["archive_sha256"]})
        validate_metal_evidence(proof, expected, inventory["source_binding"], images, target=revision)
        bindings = {path.name: ops.r.digest(ops.r.private(path))
                    for path in archive.parent.glob("*-image-binding.json")}
        if bindings != receipt.get("image_bindings"):
            raise ValueError("authenticated image binding inventory changed")
    authenticate(ops, archive, expected, campaign_sources(ops, successor=True, phase=phase),
                 successor_identity=identity, phase=phase, local_images=hosted_run_id is None)
    return expected, hashlib.sha256(receipt_data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--phase", type=int, choices=[14, 15, *SUCCESSORS], default=14)
    parser.add_argument("--suite", required=True,
                        choices=["all-security", "recovery", "recovery-current", "recovery-successor"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--verify-successor-receipt", metavar="TESTED_SHA")
    parser.add_argument("--receipt-dir", type=Path)
    parser.add_argument("--hosted-run-id", type=int)
    args = parser.parse_args(argv)
    try:
        archive = validate_selection(args.suite, args.phase)
    except ValueError as exc:
        parser.error(str(exc))
    if args.receipt_dir is not None or args.hosted_run_id is not None:
        allowed_dirs = {31: PHASE31_RECEIPT_DIRS, 35: PHASE35_RECEIPT_DIRS, 36: PHASE35_RECEIPT_DIRS}
        if (args.verify_successor_receipt is None or args.hosted_run_id is None
                or not 1 <= args.hosted_run_id < 10**20
                or args.receipt_dir not in allowed_dirs.get(args.phase, ())):
            parser.error("hosted import requires the protected phase receipt directory and run ID")
        ops = load("ops-fixtures")
        if os.geteuid() != 0 or args.receipt_dir.resolve(strict=True) != args.receipt_dir:
            parser.error("root-owned canonical receipt directory required")
        ops.r.private(args.receipt_dir, True)
        archive = args.receipt_dir / archive.name
    if args.verify_successor_receipt is not None:
        if args.suite != "recovery-successor":
            parser.error("receipt verification requires recovery-successor")
        print(*verify_successor_receipt(archive, args.verify_successor_receipt, phase=args.phase,
                                        hosted_run_id=args.hosted_run_id))
    elif args.preflight:
        print(json.dumps(preflight(args.suite, phase=args.phase), sort_keys=True))
    elif args.dry_run:
        print(json.dumps(security_commands() if args.suite == "all-security" else
                         {"phase": args.phase, "suite": args.suite, "archive": str(archive),
                          "stages": SUCCESSORS[args.phase][3] if args.suite == "recovery-successor"
                          else STAGES if args.suite == "recovery" else ("current0023-cold",)}, sort_keys=True))
    elif args.suite == "all-security":
        execute_security()
    else:
        execute_recovery(phase=args.phase, suite=args.suite)


if __name__ == "__main__":
    # Staging verifies every directory, including implicit parents made by mkdir.
    os.umask(0o077)
    main()
