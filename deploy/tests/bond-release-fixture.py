#!/usr/bin/env python3
"""Exercise the sealed bond runtime inside one owned, offline Docker fixture."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import ssl
import stat
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path("/run/birja-witness")
WITNESS = "deploy/tests/bond-release-fixture.py"
FIXTURE_FILES = {
    WITNESS: "witness.py",
    "backend/tests/bond_payment_fixtures.py": "bond_payment_fixtures.py",
    ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json": "inputs.json",
}
LABEL = "org.birja.fixture"
RUN_LABEL = "org.birja.fixture.id"
PURPOSE = "bond-release"
OPERATIONS = ("prepare", "settled", "replay")
DATABASES = {"prepare": "birja_test", "settled": "birja_test", "replay": "birja_restore_test"}
ROLE_PASSWORDS = {
    "birja_app": "test-app",
    "birja_migrator": "fixture-migrator-only",
    "birja_scheduler": "test-scheduler",
}
REDIS_URL = "redis://:test-redis@redis:6379/0"
OWNER = "phase31-bond-owner@example.com"
OTHER = "phase31-bond-sibling@example.com"
BASE_CLOCK = datetime(2026, 12, 7, 16, tzinfo=UTC)
TREASURY = "us-treasury-note-2029-10-15-4875"
CORPORATE = "northern-trust-note-2030-11-19-4150"
ORDERS = ((TREASURY, "treasury", "100"), (CORPORATE, "corporate", "2000"))
MAX_RECEIPT_BYTES = 524288


class WitnessError(ValueError):
    """Finite error messages contain no private connection or input details."""


def require(condition, message):
    if not condition:
        raise WitnessError(message)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate_binding(binding):
    required = {"version", "fixture_id", "network", "postgres", "redis", "postgres_image",
                "redis_image", "image"}
    require(isinstance(binding, dict) and set(binding) == required
            and type(binding["version"]) is int and binding["version"] == 1
            and matches(binding["fixture_id"], r"[a-f0-9]{32}"), "invalid owned fixture binding")
    require(all(matches(binding[key], r"[a-f0-9]{64}") for key in ("network", "postgres", "redis"))
            and len({binding["network"], binding["postgres"], binding["redis"]}) == 3,
            "ambiguous fixture container and network IDs")
    image = binding["image"]
    require(isinstance(image, dict) and set(image) == {
        "id", "source_commit", "app_tree", "context_sha256", "config_sha256", "rootfs_sha256",
    }, "missing exact runtime provenance")
    require(all(matches(image[key], r"[a-f0-9]{40}") for key in ("source_commit", "app_tree"))
            and all(matches(image[key], r"[a-f0-9]{64}")
                    for key in ("context_sha256", "config_sha256", "rootfs_sha256"))
            and all(matches(value, r"sha256:[a-f0-9]{64}")
                    for value in (image["id"], binding["postgres_image"], binding["redis_image"])),
            "invalid fixture source or image digest")


def validate_image(expected, observed):
    config = observed["Config"]
    require(observed["Id"] == expected["id"]
            and (config.get("Labels") or {}).get("org.opencontainers.image.revision")
            == expected["source_commit"]
            and fingerprint(config) == expected["config_sha256"]
            and fingerprint(observed["RootFS"]) == expected["rootfs_sha256"],
            "sealed runtime image mismatch")


def validate_topology(binding, network, postgres, redis, scheduler=None):
    labels = {LABEL: PURPOSE, RUN_LABEL: binding["fixture_id"]}

    def owned(actual):
        return all((actual or {}).get(key) == value for key, value in labels.items())

    required = [
        (postgres, binding["postgres"], binding["postgres_image"], "postgres"),
        (redis, binding["redis"], binding["redis_image"], "redis"),
    ]
    if scheduler is not None:
        require(matches(scheduler["Id"], r"[a-f0-9]{64}"), "invalid owned scheduler ID")
        required.append((scheduler, scheduler["Id"], binding["image"]["id"], "scheduler"))
    require(network["Id"] == binding["network"] and network["Driver"] == "bridge"
            and network["Internal"] is True and owned(network["Labels"])
            and set(network["Containers"]) == {item[1] for item in required},
            "fixture network is not exclusive and internal")
    for service, container, image_id, name in required:
        settings = service["HostConfig"]
        attached = list(service["NetworkSettings"]["Networks"].values())
        require(service["Id"] == container and service["Image"] == image_id
                and service["State"]["Running"] and owned(service["Config"]["Labels"])
                and not settings["Privileged"] and settings["PidMode"] in ("", "private")
                and not settings["PortBindings"] and len(attached) == 1
                and attached[0]["NetworkID"] == binding["network"]
                and name in (attached[0]["Aliases"] or []),
                f"unowned or incompatible {name} service")
    # Do not let a second endpoint answer either dependency's fixed DNS name.
    for name in ("postgres", "redis"):
        require(sum(name in (next(iter(service["NetworkSettings"]["Networks"].values()))["Aliases"]
                             or []) for service, *_ in required) == 1,
                "ambiguous fixture DNS alias")


def database_for(operation):
    require(operation in DATABASES, "unsupported witness operation")
    return DATABASES[operation]


def database_url(role, database):
    return f"postgresql+asyncpg://{role}:{ROLE_PASSWORDS[role]}@postgres:5432/{database}"


def private_file(path):
    require(path.is_absolute() and path == path.resolve() and path.parts[1] == "tmp",
            "requires a canonical fixture path below /tmp")
    parent = path.parent.stat()
    require(parent.st_uid == os.geteuid() and parent.st_mode & 0o077 == 0,
            "requires an owner-only fixture directory")
    if path.exists():
        file = path.stat()
        require(stat.S_ISREG(file.st_mode) and file.st_uid == os.geteuid()
                and file.st_mode & 0o022 == 0 and file.st_size <= MAX_RECEIPT_BYTES,
                "invalid fixture file")
    return path


def load_private(path):
    path = private_file(path)
    require(path.stat().st_mode & 0o077 == 0, "requires protected witness evidence")
    return json.loads(path.read_bytes())


def run_command(command, *, timeout=10, stdin=None, cwd=None):
    result = subprocess.run(command, input=stdin, capture_output=True, timeout=timeout, cwd=cwd)
    if result.returncode:
        # A child error prints one finite dispatcher error, never its connection settings.
        if result.stderr.startswith(b"bond witness: "):
            raise WitnessError(result.stderr[:220].decode().strip())
        raise WitnessError("fixture command failed")
    return result.stdout


def docker_inspect(kind, identity):
    payload = json.loads(run_command(["docker", kind, "inspect", identity]))
    require(isinstance(payload, list) and len(payload) == 1, "expected one exact inspected resource")
    return payload[0]


def write_receipt(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as receipt:
        temporary = Path(receipt.name)
        try:
            json.dump(value, receipt, sort_keys=True)
            receipt.flush()
            os.fsync(receipt.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def verify_scheduler(scheduler):
    require(matches(scheduler, r"[a-f0-9]{64}"), "requires an exact scheduler container ID")
    state = docker_inspect("container", scheduler)
    env = dict(item.split("=", 1) for item in state["Config"]["Env"])
    require(env.get("ENV") == "prod"
            and env.get("DATABASE_URL") == database_url("birja_scheduler", database_for("settled"))
            and env.get("REDIS_URL") == REDIS_URL
            and env.get("PORTFOLIO_DAILY_CAPTURE_ENABLED") == "true"
            and state["Config"]["Cmd"] == ["python", "-m", "app.tasks.scheduler"],
            "expected the ordinary restricted fixture scheduler")
    return state


def run_host(args):
    binding, ca, path = load_private(args.binding), private_file(args.ca), private_file(args.receipt)
    operation = args.operation
    require((operation == "settled") == (args.scheduler is not None), "invalid scheduler selection")
    require((operation == "prepare") == (not path.exists()), "unexpected fixture receipt state")
    validate_binding(binding)
    image = binding["image"]
    validate_image(image, docker_inspect("image", image["id"]))
    scheduler = verify_scheduler(args.scheduler) if args.scheduler else None
    validate_topology(binding, docker_inspect("network", binding["network"]),
                      docker_inspect("container", binding["postgres"]),
                      docker_inspect("container", binding["redis"]), scheduler)
    source = image["source_commit"]
    app_tree = run_command(["git", "rev-parse", f"{source}:backend/app"], cwd=ROOT).decode().strip()
    require(app_tree == image["app_tree"], "unexpected sealed application tree")
    prior = None if operation == "prepare" else load_private(path)
    marker = None if scheduler is None else json.loads(run_command([
        "docker", "exec", scheduler["Id"], "python", "-m", "app.tasks.bond_release_status",
        "check-scheduler",
    ], timeout=20))
    with tempfile.TemporaryDirectory(prefix="bond-witness-", dir=path.parent) as stage:
        stage = Path(stage)
        mounts = []
        for git_path, name in FIXTURE_FILES.items():
            contents = run_command(["git", "show", f"{source}:{git_path}"], cwd=ROOT)
            if git_path == WITNESS:
                require(contents == Path(__file__).read_bytes(), "witness source differs from release")
            (stage / name).write_bytes(contents)
            (stage / name).chmod(0o444)
            mounts.extend(["--mount", f"type=bind,src={stage / name},dst={RUNTIME / name},readonly"])
        (stage / "ca.crt").write_bytes(ca.read_bytes())
        (stage / "ca.crt").chmod(0o444)
        mounts.extend(["--mount", f"type=bind,src={stage / 'ca.crt'},dst={RUNTIME / 'ca.crt'},readonly"])
        request = {"binding": binding, "prior": prior, "marker": marker, "operation": operation}
        result = json.loads(run_command([
            "docker", "run", "--rm", "-i", "--pull", "never", "--network", binding["network"],
            "--label", f"{LABEL}={PURPOSE}", "--label", f"{RUN_LABEL}={binding['fixture_id']}",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m", "--env", "ENV=prod",
            "--entrypoint", "python", *mounts, image["id"], str(RUNTIME / "witness.py"), "child",
        ], timeout=180, stdin=json.dumps(request).encode()))
    require(result["operation"] == operation and result["source_commit"] == source,
            "unexpected child receipt")
    if operation != "replay":
        write_receipt(path, result)
    print(json.dumps(result["summary"], sort_keys=True))


@asynccontextmanager
async def runtime_engines(database):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.connection import database_connect_args
    from app.db.schema_contract import require_schema

    engines = {}
    try:
        for role in ROLE_PASSWORDS:
            settings = SimpleNamespace(
                database_url=database_url(role, database), database_ssl_ca_file=str(RUNTIME / "ca.crt"),
                env="prod",
            )
            args = database_connect_args(settings)
            tls = args["ssl"]
            require(tls.check_hostname and tls.verify_mode == ssl.CERT_REQUIRED,
                    "fixture database requires verify-full")
            engine = create_async_engine(settings.database_url, connect_args=args, hide_parameters=True)
            engines[role] = engine
            async with engine.connect() as conn:
                actual = (await conn.execute(text("""
                    SELECT session_user, current_user, current_database(), ssl,
                           (SELECT NOT (rolsuper OR rolcreaterole OR rolcreatedb
                                       OR rolreplication OR rolbypassrls)
                            FROM pg_catalog.pg_roles WHERE rolname = current_user)
                    FROM pg_catalog.pg_stat_ssl WHERE pid = pg_backend_pid()
                """))).one()
                require(tuple(actual) == (role, role, database, True, True),
                        "wrong isolated database identity")
                require(await require_schema(conn, consumer="bond_payment") == "0031",
                        "wrong isolated database revision")
        yield engines
    finally:
        for engine in engines.values():
            await engine.dispose()


class CodeOutbox:
    def __init__(self):
        self.codes = {}

    async def send_code(self, to, code):
        self.codes[to] = code


@asynccontextmanager
async def app_clients(database):
    import httpx

    from app import main
    from app.core.config import Settings

    with tempfile.NamedTemporaryFile(mode="w") as allowed:
        allowed.write(f"{OWNER}\n{OTHER}\n")
        allowed.flush()
        config = Settings(
            env="prod", database_url=database_url("birja_app", database), redis_url=REDIS_URL,
            database_ssl_ca_file=str(RUNTIME / "ca.crt"), auth_allowed_emails_file=allowed.name,
            otp_hmac_secret="fixture-bond-otp-" + "a" * 64, jwt_secret="fixture-bond-jwt-" + "b" * 64,
            email_backend="resend", email_from="phase31@example.com",
            resend_api_key="fixture-bond-email-no-network", price_source="kraken",
        )
        outbox = CodeOutbox()
        with patch.object(main, "build_email_sender", return_value=outbox):
            app = main.create_app(config)
            async with app.router.lifespan_context(app):
                transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
                async with (
                    httpx.AsyncClient(transport=transport, base_url="https://birja-fixture.invalid",
                                      timeout=5) as owner,
                    httpx.AsyncClient(transport=transport, base_url="https://birja-fixture.invalid",
                                      timeout=5) as other,
                ):
                    yield owner, other, outbox


async def request(client, method, path, status, *, expected_code=None, **options):
    response = await client.request(method, path, **options)
    require(response.status_code == status,
            f"fixture {method} {path.rsplit('/', 1)[-1]} expected {status}, received {response.status_code}")
    if status == 204:
        return None
    payload = response.json()
    if expected_code is not None:
        require(payload.get("detail", {}).get("code") == expected_code,
                f"fixture route expected refusal {expected_code}")
    return payload


def csrf(client):
    return {"X-CSRF-Token": client.cookies["bj_csrf"]}


async def sign_in(client, email, outbox):
    await request(client, "GET", "/api/v1/auth/csrf", 204)
    await request(client, "POST", "/api/v1/auth/request-code", 202, headers=csrf(client),
                  json={"email": email})
    await request(client, "POST", "/api/v2/auth/verify-code", 200, headers=csrf(client),
                  json={"email": email, "code": outbox.codes.pop(email)})
    await request(client, "GET", "/api/v1/prices", 200)
    await request(client, "GET", "/api/v1/stocks", 200)
    return (await request(client, "GET", "/api/v2/portfolios", 200))[0]["id"]


def trade_path(portfolio, key):
    return f"/api/v2/portfolios/{portfolio}/bonds/{key}/trade"


def amount(value):
    require(isinstance(value, str), "expected an exact decimal string")
    result = Decimal(value)
    require(result.is_finite(), "expected a finite decimal value")
    return result


def assert_prices(draft, expected, face, side, cash, held):
    with localcontext(prec=100):
        lot = Decimal(face)
        cents = Decimal(".01")
        clean = (expected.clean_per_100 * lot / 100).quantize(cents, rounding=ROUND_HALF_EVEN)
        total = (expected.dirty_per_100 * lot / 100).quantize(cents, rounding=ROUND_HALF_EVEN)
    delta = -total if side == "buy" else total
    expected_amounts = {
        "face": lot, "clean_amount": clean, "accrued_interest": total - clean, "total": total,
        "cash_before": cash, "cash_delta": delta, "cash_after": cash + delta,
        "face_before": held, "face_after": held + (lot if side == "buy" else -lot),
    }
    require(all(amount(draft[key]) == value for key, value in expected_amounts.items()),
            "bond preview does not match exact expected cash and face")
    mark = draft["price"]
    require(mark["price_kind"] == "modeled" and mark["model_version"] == expected.model_version
            and mark["observed_on"] == expected.observed_on.isoformat()
            and amount(mark["clean_per_100"]) == expected.clean_per_100
            and amount(mark["dirty_per_100"]) == expected.dirty_per_100
            and amount(mark["accrued_per_100"]) == expected.accrued_per_100,
            "unexpected retained price provenance")


@dataclass
class OrderClock:
    at: datetime

    def now(self):
        return self.at


async def publish_quote(migrator, packet, contract, clock):
    from app.tasks.bond_publish import publish_bond_input

    async with migrator.begin() as writer:
        result = await publish_bond_input(writer, packet, contract=contract, clock=clock.now)
        require(result.version_id is not None and result.refusal is None,
                f"fixture quote was refused ({result.refusal})")
    return result


async def order_preview(client, path, side, face):
    return await request(client, "POST", path + "/preview", 200, headers=csrf(client),
                         json={"side": side, "face": face})


def order_body(preview):
    return {
        "idempotency_key": str(uuid4()), "side": preview["side"], "face": preview["face"],
        "preview_token": preview["preview_token"],
    }


async def confirm(client, path, preview):
    body = order_body(preview)
    saved = await request(client, "POST", path + "/confirm", 201, headers=csrf(client), json=body)
    money_fields = {"face", "clean_amount", "accrued_interest", "total", "cash_before",
                    "cash_delta", "cash_after", "face_before", "face_after"}
    price_fields = {"clean_per_100", "dirty_per_100", "accrued_per_100"}
    require(all(amount(saved[key]) == amount(preview[key]) for key in money_fields)
            and all(amount(saved["price"][key]) == amount(preview["price"][key])
                    for key in price_fields)
            and all(saved["price"][key] == value for key, value in preview["price"].items()
                    if key not in price_fields)
            and all(saved[key] == preview[key] for key in ("issue_key", "issuer", "side", "portfolio_id"))
            and saved["idempotency_key"] == body["idempotency_key"],
            "confirmed fill differs from its original preview")
    return {"path": path, "request": body, "receipt": saved}


async def orders(migrator, app_role, client, portfolio, foreign):
    from bond_payment_fixtures import archived_contract_payload, controlled_quote, renew_contract

    from app.services import bond_markets
    from app.services.bond_authority import BondInputPacket, evaluate_bond_input
    from app.services.bond_payment_rules import ContractReviewPacket
    from app.tasks.bond_publish import publish_bond_contract
    from app.tasks.bond_release_status import check_admitted, check_packet

    archive = RUNTIME / "inputs.json"
    clock = OrderClock(BASE_CLOCK)
    submitted = {}
    for key, cohort, face in ORDERS:
        template = ContractReviewPacket.model_validate_json(
            json.dumps(archived_contract_payload(cohort, archive=archive))
        )
        contract = renew_contract(template, clock.at)
        packet = controlled_quote(contract, clock.at, archive=archive)
        require(check_packet(key, packet, contract, as_of=clock.at).status == "ready",
                "prepared fixture pair did not pass shared admission")
        version = await publish_quote(migrator, packet, contract, clock)
        submitted[key] = (packet, contract, version)
    async with app_role() as db:
        admitted = await check_admitted(db, as_of=clock.at)
    require({item.issue_key for item in admitted} == set(submitted)
            and all(item.status == "ready" and item.input_digest == submitted[item.issue_key][0].digest()
                    and item.version_id == submitted[item.issue_key][2].version_id for item in admitted),
            "fixture active evidence differs from staged admission")
    fills = []
    with patch.object(bond_markets, "bond_clock", clock.now):
        cash = Decimal("10000")
        for key, cohort, face in ORDERS:
            packet, contract, _ = submitted[key]
            market = await request(client, "GET", f"/api/v2/bonds/{key}", 200)
            require(market["issue_key"] == key and market["category"] == cohort
                    and market["state"] == "open", "market route did not admit the expected issue")
            path = trade_path(portfolio, key)
            await request(client, "GET", trade_path(foreign, key), 404,
                          expected_code="portfolio_unavailable")
            for side, invalid_face, reason in (
                ("buy", "50", "invalid_face"),
                ("sell", face, "insufficient_face"),
                ("buy", "100000", "insufficient_cash"),
            ):
                await request(client, "POST", path + "/preview", 422, headers=csrf(client),
                              expected_code=reason, json={"side": side, "face": invalid_face})
            previous = await order_preview(client, path, "buy", face)
            if cohort == "treasury":
                clock.at += timedelta(minutes=1)
                payload = packet.model_dump(mode="json")
                observation = payload["issue"]["observation"]
                observation["acquired_at"] = clock.at.isoformat()
                point = observation["points"][1]
                point["rate_percent"] = str(Decimal(point["rate_percent"]) + Decimal(".25"))
                observation["digest"] = payload["issue"]["benchmark"]["sha256"] = fingerprint(observation["points"])
                packet = BondInputPacket.model_validate_json(json.dumps(payload))
                await publish_quote(migrator, packet, None, clock)
                await request(client, "POST", path + "/confirm", 409, headers=csrf(client),
                              expected_code="preview_changed", json=order_body(previous))
            for side, held in (("buy", Decimal(0)), ("sell", Decimal(face))):
                draft = await order_preview(client, path, side, face)
                price = evaluate_bond_input(packet, clock.at).price
                require(price is not None, "expected current fixture price")
                assert_prices(draft, price, face, side, cash, held)
                booked = await confirm(client, path, draft)
                fills.append(booked)
                cash = amount(booked["receipt"]["cash_after"])

        key, _, face = ORDERS[0]
        path = trade_path(portfolio, key)
        original_time = clock.at
        for when, reason in ((BASE_CLOCK + timedelta(hours=6), "market_closed"),
                             (BASE_CLOCK + timedelta(days=14), "observation_expired")):
            clock.at = when
            await request(client, "POST", path + "/preview", 409, headers=csrf(client),
                          expected_code=reason, json={"side": "buy", "face": face})
        clock.at = original_time + timedelta(minutes=2)
        _, contract, _ = submitted[key]
        payload = renew_contract(contract, clock.at).model_dump(mode="json")
        payload["terms"]["review"]["outstanding"] = False
        held = ContractReviewPacket.model_validate_json(json.dumps(payload))
        async with migrator.begin() as writer:
            stopped = await publish_bond_contract(writer, held, clock=clock.now)
        require(stopped.held, "fixture standing change must hold admission")
        await request(client, "POST", path + "/preview", 409, headers=csrf(client),
                      expected_code="contract_review_hold", json={"side": "buy", "face": face})
        clock.at += timedelta(minutes=2)
        resolved = renew_contract(contract, clock.at).model_copy(update={"resolves_review_id": stopped.review_id})
        async with migrator.begin() as writer:
            result = await publish_bond_contract(writer, resolved, clock=clock.now)
            require(result.changed and not result.held, "fixture hold did not resolve")
        draft = await request(client, "GET", path, 200)
        require(amount(draft["cash"]) == cash and amount(draft["held_face"]) == 0,
                "refused fixture orders changed the selected portfolio")
    return fills, [asdict(item) for item in admitted]


async def run_child(requested):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    operation, binding = requested["operation"], requested["binding"]
    validate_binding(binding)
    database = database_for(operation)
    async with runtime_engines(database) as engines, app_clients(database) as (client, other, outbox):
        app_role = async_sessionmaker(engines["birja_app"], expire_on_commit=False)
        migrator = async_sessionmaker(engines["birja_migrator"], expire_on_commit=False)
        selected = await sign_in(client, OWNER, outbox)
        if operation != "prepare":
            raise WitnessError("unexpected witness operation")
        foreign = await sign_in(other, OTHER, outbox)
        fills, admission = await orders(migrator, app_role, client, selected, foreign)
        return {"operation": operation, "source_commit": binding["image"]["source_commit"],
                "fixture_id": binding["fixture_id"], "fills": fills, "admission": admission,
                "summary": {"stage": operation, "revision": "0031", "fills": len(fills)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    host = commands.add_parser("run")
    host.add_argument("operation", choices=OPERATIONS)
    host.add_argument("--binding", type=Path, required=True)
    host.add_argument("--ca", type=Path, required=True)
    host.add_argument("--receipt", type=Path, required=True)
    host.add_argument("--scheduler")
    commands.add_parser("child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.command == "run":
            run_host(args)
        else:
            require(Path("/.dockerenv").is_file() and Path(__file__) == RUNTIME / "witness.py"
                    and os.environ.get("ENV") == "prod", "fixture child requires the isolated runtime")
            data = sys.stdin.buffer.read(MAX_RECEIPT_BYTES + 1)
            require(len(data) <= MAX_RECEIPT_BYTES, "fixture request exceeds its size bound")
            print(json.dumps(asyncio.run(run_child(json.loads(data))), default=str))
    except Exception as exc:
        message = str(exc) if isinstance(exc, WitnessError) else type(exc).__name__
        print(f"bond witness: {message}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
