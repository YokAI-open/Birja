#!/usr/bin/env python3
"""Private, stdlib-only isolated recovery tooling."""

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
COMPOSE_SHA = "d570e22ff4d1bb5e72b07a228ff3c468f97a4d2404c51997147b7683b52f4101"
LEGACY_COMPOSE_SHA = "634eabc7c1c3e4235a2d506e7ac1b8417b5cffcca0203df6f4f578f0420ddc91"
BOOT = "birja_ops_bootstrap"
CLONE = "birja_restore_test"
RESTIC_SHA = "20d4142678d0d95ec11a4759def1b73fd9190abc9ca19e4b62d067c0b387e639"
# Config identity is distinct from registry and engine identities. Docker's
# classic store exposes the config ID; containerd exposes the manifest ID.
IMAGE_ID = "sha256:4ee05252904571f8901ceb47916108d7da51fc6ecc3edbfa4a161b8b9225051e"
INDEX_DIGEST = "sha256:adbf3d8db097696ed6e997b108b51393786be999c04d543502f8959e1bafa8de"
PLATFORM_DIGEST = (
    "sha256:42c334e9e4d30cf6f99ac6bbc411910d020b02dfb693604887e9cdc9188e3a48"
)
REGISTRY_REF = "cgr.dev/chainguard/postgres@" + INDEX_DIGEST
RECOVERY_IMAGE = "birja-recovery-postgres:verified-" + IMAGE_ID[7:]
IMAGE_PROVENANCE = ["images/registry-index.json", "images/platform-manifest.json"]

# The unreleased v10 producer uses the complete, locally built PG18.7 image.
# Earlier archive profiles retain their original registry provenance.
SUCCESSOR_POSTGRES_BUILD = "birja-postgres:18.7-openssl-4.0.4-r0"
SUCCESSOR_IMAGE_ID = "sha256:3a8038e184331377813a8ac33269b8dced26358c98a6b1a6eb75732036bd4159"
SUCCESSOR_PLATFORM_DIGEST = "sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b"
SUCCESSOR_RECOVERY_IMAGE = "birja-recovery-postgres:verified-" + SUCCESSOR_IMAGE_ID[7:]
SUCCESSOR_COMPOSE = "deploy/datastores/restore.compose.yml"
SUCCESSOR_POSTGRES_PROFILE = "postgres-18.7-openssl-4.0.4-r0"
SUCCESSOR_COMPOSE_SHA = "caaa69e03c48d0d244c084e7e35f68944470e78e8a4b44cac0a9de3ab04458c1"
CORE = [
    "deploy/backup.sh",
    "deploy/backup-status.sh",
    "deploy/backup-snapshot.py",
    "deploy/backup-quota.py",
    "deploy/backup-manifest.sql",
    "deploy/restore-check.sh",
    "deploy/verify-restore.py",
    "deploy/recovery-bundle.sh",
    "docker-compose.ops-test.yml",
]
UNITS = ["deploy/systemd/birja-backup.service", "deploy/systemd/birja-backup.timer"]
# Versioned, exact successor payload. Absence preserves old archive semantics.
PORTFOLIO_PAYLOAD_V1 = [
    "backend/alembic/versions/0015_portfolio_expansion.py",
    "backend/alembic/versions/0016_portfolio_association.py",
    "backend/alembic/versions/0017_portfolio_ownership.py",
    "backend/alembic/sql/0017_dividend_portfolio.sql",
    "backend/alembic/sql/0017_stock_portfolio.sql",
    "backend/app/db/portfolio_bootstrap.py",
    "backend/app/db/portfolio_migrate.py",
    "backend/app/db/dev_bootstrap.py",
    "deploy/tests/portfolio-execution-fixture.py",
    "deploy/tests/portfolio-smoke.py",
    "deploy/tests/portfolio-sources.py",
    "deploy/tests/portfolio-retained-sources.json",
    "deploy/tests/run-portfolio-validation.py",
    "deploy/tests/ops-fixtures.py",
    "deploy/tests/selected-cutover.py",
    "deploy/tests/test-rollback-db-security.sh",
]
PROVENANCE = {
    "SHA256SUMS": "fb520966ee01d2a3d4219c66762c66efa56300833b6f639f36082b7462f91cb8",
    "SHA256SUMS.asc": "649f3a48d322c3d7a457ef58e2dc4c5094b1f823192cdbac3f092ea23e194d9a",
    "gpg-key-alex.asc": "e4f09134173fdd60ece4454d30e38459d172f3ea9a97b32a37324b4f0515a289",
}
PORTFOLIO_PAYLOAD_V2 = PORTFOLIO_PAYLOAD_V1 + [
    'backend/alembic/versions/0018_portfolio_management_expansion.py',
    'backend/alembic/versions/0019_portfolio_management_backfill.py',
    'backend/alembic/versions/0020_portfolio_management_authority.py',
    'backend/alembic/sql/0019_portfolio_metadata.sql',
    'backend/alembic/sql/0020_portfolio_management.sql',
    'backend/app/models/user.py', 'backend/app/models/portfolio_creation.py',
    'backend/app/db/schema_contract.py', 'backend/app/services/accounts.py',
    'deploy/db/bootstrap-roles.sql',
    'deploy/tests/portfolio-management-recovery-fixture.py',
    'deploy/tests/fixtures/portfolio-recovery-0020.json',
]
MANAGEMENT_SOURCE_SHA256 = {
    'app/db/portfolio_bootstrap.py': 'b2f3326a7b19392491c7133fcc9cc34816dcf5b29360a1fc9fdd44ec68ec117c',
    'alembic/versions/0018_portfolio_management_expansion.py': '8e63586555c85b6f6495d0da1bad4b8a455e5de71249a0f08e2c758e4b22b0b0',
    'alembic/versions/0019_portfolio_management_backfill.py': '75f40d134e05ebdf06b15bff677d866474aa34ac64bdf66ec412bc8e0615f66d',
    'alembic/versions/0020_portfolio_management_authority.py': 'b6e304a0d3b610468caa93a893f300138269efcc5c80f014fa7c77a58eafcc9c',
    'alembic/sql/0019_portfolio_metadata.sql': 'a26d4230843f75af9202fce71a771818d0bd7f041777a8a01a0d53a8df7a7c65',
    'alembic/sql/0020_portfolio_management.sql': '9fe1fd5706df5ac319f7a70dcfe73a437f0886ba7e4a827758fa8c414106963d',
}


PORTFOLIO_PAYLOAD_V3 = PORTFOLIO_PAYLOAD_V2 + [
    'backend/alembic/versions/0021_portfolio_closure_schema.py',
    'backend/alembic/versions/0022_portfolio_closure_provenance.py',
    'backend/alembic/versions/0023_portfolio_closure_authority.py',
    'backend/alembic/sql/0023_portfolio_closure.sql',
    'backend/app/models/portfolio_lifecycle.py',
    'backend/app/models/__init__.py',
    'backend/app/models/corporate_action.py',
    'backend/app/services/portfolio_closure.py',
    'backend/app/services/stock_ownership.py',
    'backend/app/services/corporate_actions.py',
    'deploy/tests/portfolio-closure-recovery-fixture.py',
    'deploy/tests/fixtures/portfolio-recovery-0023.json',
]
PORTFOLIO_PAYLOAD_V4 = PORTFOLIO_PAYLOAD_V3 + [
    'backend/alembic/versions/0024_stock_halt_snapshot.py',
    'backend/alembic/sql/0024_stock_halt_snapshot.sql',
]
PORTFOLIO_PAYLOAD_V5 = PORTFOLIO_PAYLOAD_V4 + [
    'backend/alembic/versions/0025_stock_catalog.py',
    'backend/alembic/sql/0025_stock_catalog.sql',
    'backend/app/models/stock_catalog.py',
]
PORTFOLIO_PAYLOAD_V6 = PORTFOLIO_PAYLOAD_V5 + [
    'backend/alembic/versions/0026_stock_catalog_finance.py',
    'backend/alembic/sql/0026_stock_catalog_finance.sql',
    'backend/alembic/sql/0026_stock_catalog_execution.sql',
    'backend/alembic/sql/0026_stock_catalog_actions.sql',
    'backend/app/models/stock_catalog_finance.py',
    'backend/app/models/price.py',
]
PORTFOLIO_PAYLOAD_V7 = PORTFOLIO_PAYLOAD_V6 + [
    'backend/alembic/versions/0027_stock_catalog_nyse_source.py',
]
PORTFOLIO_PAYLOAD_V8 = PORTFOLIO_PAYLOAD_V7 + [
    'backend/alembic/versions/0028_portfolio_daily_values.py',
    'backend/alembic/sql/0028_portfolio_daily_values.sql',
    'backend/app/models/portfolio_daily_value.py',
    'backend/app/services/portfolio_daily_values.py',
    'backend/app/tasks/portfolio_daily_values.py',
    'backend/app/schemas/portfolio_daily_values.py',
]
PORTFOLIO_PAYLOAD_V9 = PORTFOLIO_PAYLOAD_V8 + [
    'backend/alembic/versions/0029_stock_dividend_launch.py',
    'backend/alembic/sql/0029_stock_dividend_launch.sql',
    'backend/app/core/config.py',
    'backend/app/models/dividend.py',
    'backend/app/tasks/stock_dividend_activation.py',
    'backend/app/tasks/dividends.py',
    'backend/app/tasks/scheduler.py',
]
PORTFOLIO_PAYLOAD_V10 = PORTFOLIO_PAYLOAD_V9 + [
    'backend/alembic/sql/0030_bond_trading.sql',
    'backend/alembic/sql/0031_bond_payments.sql',
    'backend/alembic/versions/0030_bond_trading.py',
    'backend/alembic/versions/0031_bond_payments.py',
    'backend/app/models/bond.py',
    'backend/app/models/bond_payment.py',
    'backend/app/services/bond_authority.py',
    'backend/app/services/bond_markets.py',
    'backend/app/services/bond_payment_rules.py',
    'backend/app/services/bond_qualification.py',
    'backend/app/services/bond_trade_math.py',
    'backend/app/services/bond_trading.py',
    'backend/app/tasks/bond_payments.py',
    'backend/app/tasks/bond_publish.py',
    'backend/app/tasks/bond_qualification.py',
    'backend/app/tasks/bond_release_status.py',
    'deploy/bond-release-stage.py',
    'deploy/tests/bond-release-fixture.py',
]
PORTFOLIO_PAYLOAD_V11 = PORTFOLIO_PAYLOAD_V10 + [
    'backend/alembic/sql/0032_metal_trading.sql',
    'backend/alembic/sql/0033_portfolio_daily_metal_values.sql',
    'backend/alembic/versions/0032_metal_trading.py',
    'backend/alembic/versions/0033_portfolio_daily_metal_values.py',
    'backend/app/db/metal_bootstrap.py',
    'backend/app/models/metal.py',
    'backend/app/services/metal_daily.py',
    'backend/app/services/metal_markets.py',
    'backend/app/services/metal_qualification.py',
    'backend/app/services/metal_trade_math.py',
    'backend/app/services/metal_trading.py',
    'backend/app/services/metal_valuation.py',
    'backend/app/tasks/metal_readiness.py',
    'backend/app/tasks/metal_scheduler.py',
    'docker-compose.prod.yml',
    'deploy/deploy-entrypoint.sh',
    'deploy/deploy.sh',
    'deploy/metal-release-stage.py',
]
PORTFOLIO_PAYLOAD_V12 = PORTFOLIO_PAYLOAD_V11 + [
    'backend/alembic/versions/0034_stock_cash_review.py',
    'backend/app/services/stock_catalog_trading.py',
    'backend/app/services/stock_eligibility.py',
    'backend/app/services/stock_quotes.py',
    'backend/app/services/stock_valuation.py',
    'backend/app/tasks/stock_actions.py',
]
METAL_REVISIONS = ('0033', '0034')
BOND_REVISIONS = ('0031', *METAL_REVISIONS)
LAUNCH_REVISIONS = ('0029', *BOND_REVISIONS)
DAILY_REVISIONS = ('0028', *LAUNCH_REVISIONS)
CATALOG_FINANCE_REVISIONS = ('0026', '0027', *DAILY_REVISIONS)
CATALOG_REVISIONS = ('0025', *CATALOG_FINANCE_REVISIONS)
CLOSURE_REVISIONS = ('0023', '0024', *CATALOG_REVISIONS)
BOND_RECOVERY_PROFILE = 'deploy-recovery-v11'
METAL_RECOVERY_PROFILE = 'deploy-recovery-v12'
CASH_REVIEW_RECOVERY_PROFILE = 'deploy-recovery-v13'
STAGED_PROFILES = {
    BOND_RECOVERY_PROFILE: (10, '0031', 'deploy-recovery-v10', 9, '0029'),
    METAL_RECOVERY_PROFILE: (11, '0033', BOND_RECOVERY_PROFILE, 10, '0031'),
    CASH_REVIEW_RECOVERY_PROFILE: (12, '0034', METAL_RECOVERY_PROFILE, 11, '0033'),
}
RECOVERY_PROFILES = tuple('deploy-recovery-v' + str(number) for number in range(2, 14))
CLOSURE_SOURCE_SHA256 = {
    'backend/app/db/portfolio_bootstrap.py': '15d84249e11bad99c8e259c54680fdc5303e6771c63b501c71f79601ab0bc071',
    'backend/app/db/portfolio_migrate.py': 'bfc2990eca9e70993b228b7ca52ab7c47fb17610719944779ad97b94dd57cd17',
    'backend/app/db/schema_contract.py': 'c48e0aee909bad9ff263d1ccc2552b17921c9a802ba0b6f75a30fdffbbfd4542',
    'backend/app/models/portfolio_lifecycle.py': 'ffa11aeeee35f0843135808f60c412fb9e327e8a1dc672a1f86bb0d5f416951c',
    'backend/app/models/__init__.py': '6856ecbbdfe51305caf3ab0fa1061b08d9f105a6eb73beb4240510508232ae9d',
    'backend/app/models/corporate_action.py': 'ec268ad87ef8b1df2509da3513932c50a6b9f007786298694f97377a23eb8077',
    'backend/app/services/portfolio_closure.py': 'ef21a9be97efdda0989e55cede877ea624ae654f0bdc74984ea118c76703e025',
    'backend/app/services/stock_ownership.py': 'fe4a317f806998a4804abcf0dbb53e5bd891227440abaa834f8a91b391ad052d',
    'backend/app/services/corporate_actions.py': 'da69ac8e46daf54bb6751bd414248402931b4693b51ec2594ecc8a1aa2a95e2e',
    'backend/alembic/versions/0021_portfolio_closure_schema.py': '737446365d1304dc3721ced552102cde4d386b07031823eaf33967961732c81c',
    'backend/alembic/versions/0022_portfolio_closure_provenance.py': '0c3467650b7b308e7e4bb3f03f1e8f58d1f1ee8fe09c3361353a9036fea48cdb',
    'backend/alembic/versions/0023_portfolio_closure_authority.py': 'd62c175438c9b1022771df1cac6e4b9333f77a2b8c3375aa365840daa78ce8b5',
    'backend/alembic/sql/0023_portfolio_closure.sql': '59577ba16c9e9ea9740c2cb0d171b7006931bb6b1b9e5d0408c9a6f673f7c920',
    'deploy/db/bootstrap-roles.sql': 'd8010e470c14cc397f29ae86eb55c1e8918fa39751083c8fa7435a8105c58265',
    'deploy/tests/portfolio-closure-recovery-fixture.py': 'b8ecf20867f61c3dabbba6ab0e55f5db1a08f5c59c220b9c38fa59da6cc3c4d3',
    'deploy/tests/portfolio-execution-fixture.py': 'b6f0e486401116535f101f3529e648690d3c7fed6324b94c3e40a06bf5f5e42f',
}

REPORTED_HALT_SOURCE_SHA256 = {
    **CLOSURE_SOURCE_SHA256,
    'deploy/tests/portfolio-closure-recovery-fixture.py': '8ff1a41a6efd2ddc144330727dce9f2eac98690e529a36fc08c5dbaac3b7323e',
    'backend/app/db/portfolio_bootstrap.py': '2b2fd62abb5fbd7915172de17a3bdee13f5957a00216932f32897ded30547fb5',
    'backend/app/db/portfolio_migrate.py': 'c604cdd6ba5cdc1c991a1c3783d7af58cd9b416cb731b07bfbda8310047eea35',
    'backend/app/db/schema_contract.py': '3b8c8dee9e2211365a322efe2be44ebb921d640edfdcd9ae0a52bd365092f324',
    'deploy/db/bootstrap-roles.sql': '07d678d22ef3a75c2539eea33cc0424e0ba9812df773f81e365fce10e2407315',
    'backend/alembic/versions/0024_stock_halt_snapshot.py': '792f45724769b22df272a119633bc19a789e8b4153dedc96397b4ba0efcad7fd',
    'backend/alembic/sql/0024_stock_halt_snapshot.sql': 'fa19099943dd885cfa3548cd45f25fb5d5150307524ea41d0cae0aa4b2c6e986',
}

def closure_source(root=None, *, revision='0023', allow_successor=True):
    """Authenticate successor code before importing authority helpers."""
    contract = recovery_contract(revision if root is None else None)
    contract.require_closure_source(root, revision=revision, allow_successor=allow_successor)


def management_source(root=None):
    """Fixed source pins precede importing any current authority constants."""
    root = Path(root) if root is not None else HERE.parent / 'backend'
    for name, expected in MANAGEMENT_SOURCE_SHA256.items():
        path = root / name
        require(path.is_file() and not path.is_symlink() and path.resolve() == path)
        require(digest(path) == expected)


def portfolio_payload_files(inventory):
    payload = inventory['portfolio_payload']
    version = payload.get('version')
    require(type(version) is int and version in range(1, 13))
    return {1: PORTFOLIO_PAYLOAD_V1, 2: PORTFOLIO_PAYLOAD_V2,
            3: PORTFOLIO_PAYLOAD_V3, 4: PORTFOLIO_PAYLOAD_V4, 5: PORTFOLIO_PAYLOAD_V5,
            6: PORTFOLIO_PAYLOAD_V6, 7: PORTFOLIO_PAYLOAD_V7, 8: PORTFOLIO_PAYLOAD_V8,
            9: PORTFOLIO_PAYLOAD_V9, 10: PORTFOLIO_PAYLOAD_V10,
            11: PORTFOLIO_PAYLOAD_V11, 12: PORTFOLIO_PAYLOAD_V12}[version]


def require(value):
    if not value:
        raise ValueError("recovery guard")


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def private(path, directory=False):
    p = Path(path)
    require(p.is_absolute() and p == p.resolve())
    for component in [p, *p.parents]:
        require(not component.is_symlink())
    s = p.stat()
    require(s.st_uid == os.geteuid() and s.st_mode & 0o077 == 0)
    require(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))
    return p


def synthetic_path(path, exists=True):
    p = Path(path)
    require(p.is_absolute() and p == p.resolve())
    require(
        len(p.parts) >= 4
        and p.parts[1] == "tmp"
        and (p.parts[2].startswith("birja-backup-test-")
             or p in (Path("/tmp/birja-phase12-proof/recovery.tar.gz"),
                      Path("/tmp/birja-phase13-proof/recovery.tar.gz"),
                      Path("/tmp/birja-phase14-proof/recovery.tar.gz"),
                      Path("/tmp/birja-phase15-proof/recovery.tar.gz")))
    )
    private(Path(*p.parts[:3]), True)
    for component in [p, *list(p.parents)[:-1]]:
        require(not component.is_symlink())
        if component.exists() and component != Path("/tmp"):
            st = component.stat()
            require(st.st_uid == os.geteuid() and st.st_mode & 0o022 == 0)
    return private(p) if exists else p


def runtime():
    require(
        platform.system() == "Linux"
        and platform.machine() == "x86_64"
        and sys.version_info >= (3, 11)
    )
    commands = {
        "bash": ["bash", "--version"],
        "python3": ["python3", "--version"],
        "docker": ["docker", "--version"],
        "compose": ["docker", "compose", "version"],
        "tar": ["tar", "--version"],
        "flock": ["flock", "--version"],
        "realpath": ["realpath", "--version"],
        "sha256sum": ["sha256sum", "--version"],
        "install": ["install", "--version"],
        "systemd": ["systemctl", "--version"],
    }
    versions = {k: call(v).decode().splitlines()[0] for k, v in commands.items()}
    require(
        "GNU bash, version 5." in versions["bash"]
        and re.search(r"Compose version v[25]\.", versions["compose"])
    )
    require(Path("/etc/ssl/certs/ca-certificates.crt").is_file())
    return {
        "versions": versions,
        "platform": "linux/amd64",
        "ca_store": "/etc/ssl/certs/ca-certificates.crt",
        "backend": "S3 HTTPS; no jq/uv/app dependency",
    }


def tar_members(tar):
    members = tar.getmembers()
    names = [m.name for m in members]
    require(len(names) == len(set(names)))
    for m in members:
        require(m.isfile() and 0 <= m.size <= 1_000_000_000)
        require(
            m.name
            and not m.name.startswith("/")
            and all(x not in {"", ".", ".."} for x in m.name.split("/"))
        )
        require(m.mode & 0o022 == 0 and m.uid == 0 and m.gid == 0)
    return set(names)


def sha_bytes(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def verify_image_provenance(index_bytes, manifest_bytes, config_bytes):
    require(sha_bytes(index_bytes) == INDEX_DIGEST)
    require(sha_bytes(manifest_bytes) == PLATFORM_DIGEST)
    require(sha_bytes(config_bytes) == IMAGE_ID)
    index, manifest, config = map(
        json.loads, [index_bytes, manifest_bytes, config_bytes]
    )
    selected = [
        m
        for m in index["manifests"]
        if m.get("platform", {}).get("os") == "linux"
        and m.get("platform", {}).get("architecture") == "amd64"
    ]
    require(len(selected) == 1)
    require(
        selected[0]["digest"] == PLATFORM_DIGEST
        and selected[0]["size"] == len(manifest_bytes)
    )
    require(
        manifest["config"]["digest"] == IMAGE_ID
        and manifest["config"]["size"] == len(config_bytes)
    )
    require(config["os"] == "linux" and config["architecture"] == "amd64")


def verified_blob(image, descriptor):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", descriptor["digest"]))
    name = "blobs/sha256/" + descriptor["digest"][7:]
    member = image.getmember(name)
    require(member.isfile() and member.size == descriptor["size"])
    require(
        "sha256:" + hashlib.file_digest(image.extractfile(member), "sha256").hexdigest()
        == descriptor["digest"]
    )
    return name


def verify_saved_roots(image, saved_index, index_bytes):
    # Docker29 may retain the selected platform's attestation sibling. Accept
    # only the optional sibling authenticated by our exact pinned registry
    # index, then authenticate every manifest/config/payload byte it references.
    source = json.loads(index_bytes)["manifests"]
    attestations = [
        d
        for d in source
        if d.get("annotations", {}).get("vnd.docker.reference.type")
        == "attestation-manifest"
        and d.get("annotations", {}).get("vnd.docker.reference.digest")
        == PLATFORM_DIGEST
        and d.get("platform") == {"os": "unknown", "architecture": "unknown"}
    ]
    require(len(attestations) <= 1)
    trusted = {d["digest"]: d for d in source if d["digest"] == PLATFORM_DIGEST}
    trusted.update({d["digest"]: d for d in attestations})
    roots = saved_index["manifests"]
    digests = [d["digest"] for d in roots]
    require(PLATFORM_DIGEST in digests and len(digests) == len(set(digests)))
    require(set(digests) <= set(trusted))
    extra_blobs = set()
    for descriptor in roots:
        approved = trusted[descriptor["digest"]]
        require(
            descriptor["size"] == approved["size"]
            and descriptor.get("mediaType") == approved.get("mediaType")
        )
        require(
            not descriptor.get("platform")
            or descriptor["platform"] == approved["platform"]
        )
        if descriptor["digest"] == PLATFORM_DIGEST:
            continue
        require(
            descriptor.get("annotations", {}).get("io.containerd.manifest.subject")
            == PLATFORM_DIGEST
        )
        name = verified_blob(image, approved)
        extra_blobs.add(name)
        attestation = json.load(image.extractfile(name))
        extra_blobs.add(verified_blob(image, attestation["config"]))
        for layer in attestation["layers"]:
            require(layer["mediaType"] == "application/vnd.in-toto+json")
            extra_blobs.add(verified_blob(image, layer))
    return extra_blobs


def verify_saved_image(fileobj, index_bytes, manifest_bytes, *, successor=False):
    # Inspect the Docker-save manifest and actual config bytes without loading.
    # Both classic .json paths and OCI blob paths are supported explicitly.
    config_id, platform_id = (
        (SUCCESSOR_IMAGE_ID, SUCCESSOR_PLATFORM_DIGEST)
        if successor else (IMAGE_ID, PLATFORM_DIGEST)
    )
    with tarfile.open(fileobj=fileobj, mode="r:") as image:
        names = image.getnames()
        require(len(names) == len(set(names)))
        for member in image:
            require(member.isfile() or member.isdir())
            require(
                not member.name.startswith("/") and ".." not in Path(member.name).parts
            )
        manifest = json.load(image.extractfile("manifest.json"))
        require(len(manifest) == 1)
        require(not manifest[0].get("RepoTags"))
        config_name = manifest[0]["Config"]
        require(config_name in {config_id[7:] + ".json", "blobs/sha256/" + config_id[7:]})
        config_bytes = image.extractfile(config_name).read()
        if successor:
            require(sha_bytes(index_bytes) == INDEX_DIGEST)
            require(sha_bytes(manifest_bytes) == PLATFORM_DIGEST)
            require(sha_bytes(config_bytes) == config_id)
            config = json.loads(config_bytes)
            require(config["os"] == "linux" and config["architecture"] == "amd64")
        else:
            verify_image_provenance(index_bytes, manifest_bytes, config_bytes)
        # OCI imports use this manifest as their engine identity. Authenticate
        # its bytes and layers too, rather than trusting a mutable local tag.
        blob = "blobs/sha256/" + platform_id[7:]
        if blob in names:
            actual_manifest = image.extractfile(blob).read()
            require(sha_bytes(actual_manifest) == platform_id)
            if not successor:
                require(actual_manifest == manifest_bytes)
            doc = json.loads(actual_manifest)
            require(doc["config"]["digest"] == config_id and doc["config"]["size"] == len(config_bytes))
            require(
                manifest[0]["Layers"]
                == ["blobs/sha256/" + layer["digest"][7:] for layer in doc["layers"]]
            )
            saved_index = json.load(image.extractfile("index.json"))
            allowed_blobs = {blob, config_name, *manifest[0]["Layers"]}
            if successor:
                roots = saved_index["manifests"]
                require(len(roots) == 1 and roots[0]["digest"] == platform_id)
                require(roots[0]["size"] == len(actual_manifest))
                require(roots[0].get("platform") in (None, {"architecture": "amd64", "os": "linux"}))
                members = {member.name for member in image.getmembers() if member.isfile()}
                require(members - {"oci-layout"} == {"index.json", "manifest.json", *allowed_blobs})
                if "oci-layout" in members:
                    require(json.load(image.extractfile("oci-layout")) == {"imageLayoutVersion": "1.0.0"})
            else:
                allowed_blobs.update(verify_saved_roots(image, saved_index, index_bytes))
            require(
                {name for name in names if name.startswith("blobs/sha256/")}
                == allowed_blobs
            )
            for layer in doc["layers"]:
                name = "blobs/sha256/" + layer["digest"][7:]
                member = image.getmember(name)
                require(member.size == layer["size"])
                require(
                    "sha256:"
                    + hashlib.file_digest(
                        image.extractfile(member), "sha256"
                    ).hexdigest()
                    == layer["digest"]
                )
        else:
            config = json.loads(config_bytes)
            require(
                {m.name for m in image.getmembers() if m.isfile()}
                == {"manifest.json", config_name, *manifest[0]["Layers"]}
            )
            require(len(manifest[0]["Layers"]) == len(config["rootfs"]["diff_ids"]))
            for name, expected in zip(
                manifest[0]["Layers"], config["rootfs"]["diff_ids"], strict=True
            ):
                require(
                    "sha256:"
                    + hashlib.file_digest(image.extractfile(name), "sha256").hexdigest()
                    == expected
                )


def image_inspect(ref, *, successor=False):
    rows = json.loads(
        call(["docker", "image", "inspect", ref, "--platform", "linux/amd64"])
    )
    require(len(rows) == 1)
    row = rows[0]
    # A registry pull can retain the multi-platform index as engine ID.
    # Cold import binds only the authenticated platform/config identities.
    identities = ({SUCCESSOR_IMAGE_ID, SUCCESSOR_PLATFORM_DIGEST}
                  if successor else {IMAGE_ID, PLATFORM_DIGEST})
    if not successor and ref == REGISTRY_REF:
        identities.add(INDEX_DIGEST)
    require(row["Id"] in identities)
    require(row["Os"] == "linux" and row["Architecture"] == "amd64")
    return row["Id"]


def bind_recovery_image(*, successor=False):
    # Only identities authenticated from the archive graph may be selected.
    # No registry reference, RepoDigest, floating tag or pull is consulted.
    config_id, platform_id, image = (
        (SUCCESSOR_IMAGE_ID, SUCCESSOR_PLATFORM_DIGEST, SUCCESSOR_RECOVERY_IMAGE)
        if successor else (IMAGE_ID, PLATFORM_DIGEST, RECOVERY_IMAGE)
    )
    image_options = {"successor": True} if successor else {}
    for identity in [config_id, platform_id]:
        try:
            engine_id = image_inspect(identity, **image_options)
        except ValueError:
            continue
        require(engine_id == identity)
        call(["docker", "image", "tag", engine_id, image])
        require(loaded_recovery_image(**image_options) == engine_id)
        return engine_id
    raise ValueError("verified imported recovery image missing")


def loaded_recovery_image(*, successor=False):
    if successor:
        return image_inspect(SUCCESSOR_RECOVERY_IMAGE, successor=True)
    return image_inspect(RECOVERY_IMAGE)


def registry_manifests():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise ValueError("registry redirect rejected")

    opener = urllib.request.build_opener(NoRedirect)

    def fetch(url, headers=None):
        require(url.startswith("https://cgr.dev/"))
        request = urllib.request.Request(url, headers=headers or {})
        with opener.open(request, timeout=30) as response:
            require(response.geturl() == url and response.status == 200)
            data = response.read(2_000_001)
        require(len(data) <= 2_000_000)
        return data

    token = json.loads(
        fetch(
            "https://cgr.dev/token?service=cgr.dev&scope=repository%3Achainguard%2Fpostgres%3Apull"
        )
    )["token"]
    require(isinstance(token, str) and 0 < len(token) <= 100_000 and "\n" not in token and "\r" not in token)
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json,application/vnd.oci.image.manifest.v1+json",
    }
    base = "https://cgr.dev/v2/chainguard/postgres/manifests/"
    index, manifest = (
        fetch(base + d, headers) for d in [INDEX_DIGEST, PLATFORM_DIGEST]
    )
    require(sha_bytes(index) == INDEX_DIGEST and sha_bytes(manifest) == PLATFORM_DIGEST)
    return index, manifest


def successor_postgres(inventory):
    profile = inventory.get("recovery_profile")
    payload = inventory.get("portfolio_payload", {})
    if profile in STAGED_PROFILES or payload.get("version") in (10, 11, 12):
        require(profile in STAGED_PROFILES)
        version, revision, *_ = STAGED_PROFILES[profile]
        require((payload.get("version"), payload.get("revision")) == (version, revision))
        require(inventory.get("postgres_profile") == SUCCESSOR_POSTGRES_PROFILE)
        return True
    if "postgres_profile" not in inventory:
        return False
    require(inventory["postgres_profile"] == SUCCESSOR_POSTGRES_PROFILE)
    require(profile == "deploy-recovery-v10")
    require(payload.get("version") == 9)
    return True


def require_metal_source_binding(inventory):
    source = inventory['source_binding']
    require(set(source) == {'commit', 'app_tree', 'alembic_tree', 'compose_sha256'})
    require(all(re.fullmatch(r"[a-f0-9]{40}", source[key])
                for key in ('commit', 'app_tree', 'alembic_tree')))
    require(re.fullmatch(r"[a-f0-9]{64}", source['compose_sha256']))
    require(source['commit'] == inventory.get('tested_source'))
    return source


def verified_metal_checkout(root, paths):
    """Bind the staged recovery payload and sealed runtime trees to Git."""
    root = Path(root).resolve(strict=True)

    def git(*args):
        return call(["/usr/bin/git", "-c", "safe.directory=" + str(root),
                     "-C", str(root), *args])

    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    require(re.fullmatch(r"[a-f0-9]{40}", commit))
    require(not git("status", "--porcelain", "--untracked-files=all", "--",
                    "backend/app", "backend/alembic", *paths))
    for name in paths:
        path = root / name
        require(path.is_file() and not path.is_symlink() and path.resolve() == path)
        require(path.read_bytes() == git("show", commit + ":" + name))
    source = {
        'commit': commit,
        'app_tree': git("rev-parse", commit + ":backend/app").decode("ascii").strip(),
        'alembic_tree': git("rev-parse", commit + ":backend/alembic").decode("ascii").strip(),
        'compose_sha256': digest(root / "docker-compose.prod.yml"),
    }
    return require_metal_source_binding({'source_binding': source, 'tested_source': commit})


def bundle_verify(archive, sha, required_profile=None):
    p = (
        synthetic_path(archive)
        if str(archive).startswith("/tmp/")
        else private(archive)
    )
    require(re.fullmatch(r"[0-9a-f]{64}", sha) and digest(p) == sha)
    with tarfile.open(p, "r:") as t:
        names = tar_members(t)
        require({"INVENTORY.json", "SHA256SUMS"} <= names)
        inventory = json.load(t.extractfile("INVENTORY.json"))
        version = inventory.get('portfolio_payload', {}).get('version')
        if "tested_source" in inventory:
            source = inventory["tested_source"]
            require(
                version in (10, 11, 12) and isinstance(source, str)
                and re.fullmatch(r"[0-9a-f]{40}", source) is not None
            )
        if version in (11, 12):
            require_metal_source_binding(inventory)
        else:
            require('source_binding' not in inventory)
        if version in range(3, 13):
            require({'schema_contract', 'retained_source_payloads'} <= inventory.keys())
            require(inventory['recovery_profile'] == 'deploy-recovery-v' + str(version + 1))
            require(inventory['retained_source_payloads'] == retained_closure_sources(version))
            require(set(inventory['schema_contract']) == {'revisions', 'payload_sha256'})
            require(set(inventory['schema_contract']['payload_sha256']) == set(CONTRACT_PAYLOAD))
        if inventory.get('portfolio_payload', {}).get('version') == 2:
            # Successor completeness is mandatory, even when an archive has
            # been coherently repackaged with new inventory/checksum bytes.
            require({'schema_contract', 'retained_source_payloads'} <= inventory.keys())
            retained = dict(RETAINED_SOURCE_PAYLOADS)
            retained['sources/portfolio0017.tar'] = '361a0fafbb6f1645d7beb9caeadb8bd46c85abc739d957dce7fc439b64eba248'
            require(inventory['retained_source_payloads'] == retained)
            require(set(inventory['schema_contract']) == {'revisions', 'payload_sha256'})
            require(inventory['schema_contract']['revisions'] ==
                    ['0007','0008','0009','0010','0011','0012','0013','0014','0017','0020'])
            require(set(inventory['schema_contract']['payload_sha256']) == set(CONTRACT_PAYLOAD))
        allowed = set(
            CORE
            + [
                "tools/restic",
                "images/postgres.tar",
                "provenance/verified.json",
                "INVENTORY.json",
                "SHA256SUMS",
            ]
            + IMAGE_PROVENANCE
            + ["provenance/" + n for n in PROVENANCE]
        )
        successor = successor_postgres(inventory)
        if successor:
            allowed.add(SUCCESSOR_COMPOSE)
        require(inventory["units"] == UNITS)
        allowed.update(inventory["units"])
        if "retained_source_payloads" in inventory:
            retained = dict(RETAINED_SOURCE_PAYLOADS)
            if inventory.get('portfolio_payload', {}).get('version') == 2:
                retained['sources/portfolio0017.tar'] = '361a0fafbb6f1645d7beb9caeadb8bd46c85abc739d957dce7fc439b64eba248'
            elif version in range(3, 13):
                retained = retained_closure_sources(version)
            require(inventory["retained_source_payloads"] == retained)
            allowed.update(retained)
        if "portfolio_payload" in inventory:
            payload_files = portfolio_payload_files(inventory)
            if inventory['portfolio_payload']['version'] == 2:
                require(inventory.get('recovery_profile') == 'deploy-recovery-v3')
            require(set(inventory["portfolio_payload"]["sha256"]) == set(payload_files))
            allowed.update(payload_files)
        require(
            names == allowed
            and inventory["files"] == sorted(allowed - {"SHA256SUMS", "INVENTORY.json"})
        )
        require(
            inventory["image_id"] == (SUCCESSOR_IMAGE_ID if successor else IMAGE_ID)
            and inventory["registry_index_digest"] == INDEX_DIGEST
            and inventory["platform_manifest_digest"] == (SUCCESSOR_PLATFORM_DIGEST if successor else PLATFORM_DIGEST)
            and inventory["registry_reference"] == REGISTRY_REF
            and inventory["restic_sha256"] == RESTIC_SHA
        )
        sums = t.extractfile("SHA256SUMS").read().decode().splitlines()
        expected = {}
        for line in sums:
            h, name = line.split("  ")
            require(re.fullmatch(r"[0-9a-f]{64}", h) and name not in expected)
            expected[name] = h
        require(set(expected) == names - {"SHA256SUMS"})
        for name, h in expected.items():
            require(hashlib.file_digest(t.extractfile(name), "sha256").hexdigest() == h)
        if "retained_source_payloads" in inventory:
            require(all(expected[name] == value for name, value in retained.items()))
        verify_contract_inventory(inventory, expected)
        verify_portfolio_inventory(inventory, expected)
        require(expected["tools/restic"] == RESTIC_SHA)
        require(expected["docker-compose.ops-test.yml"] in (COMPOSE_SHA, LEGACY_COMPOSE_SHA))
        if successor:
            require(expected[SUCCESSOR_COMPOSE] == SUCCESSOR_COMPOSE_SHA)
        require(all(expected["provenance/" + n] == h for n, h in PROVENANCE.items()))
        proof = json.load(t.extractfile("provenance/verified.json"))
        require(
            proof
            == {
                "fingerprint": "CF8F18F2844575973F79D4E191A6868BD3F7A907",
                "binary_sha256": RESTIC_SHA,
                "compressed_sha256": "f415415624dcc452f2a02b8c33641791a8c6d6d3b65bbb3543fcf9a25151585c",
                "signature": "GOODSIG VALIDSIG; verified 2026-11-02; official restic 0.19.1 linux amd64",
            }
        )
        verify_saved_image(
            t.extractfile("images/postgres.tar"),
            t.extractfile(IMAGE_PROVENANCE[0]).read(),
            t.extractfile(IMAGE_PROVENANCE[1]).read(),
            **({"successor": True} if successor else {}),
        )
        if required_profile is not None:
            require(
                required_profile in RECOVERY_PROFILES
                and inventory.get("recovery_profile") == required_profile
            )
            require((required_profile == 'deploy-recovery-v3') ==
                    (inventory.get('portfolio_payload', {}).get('version') == 2))
            require((required_profile == 'deploy-recovery-v4') == (version == 3))
            require((required_profile == 'deploy-recovery-v5') == (version == 4))
            require((required_profile == 'deploy-recovery-v6') == (version == 5))
            require((required_profile == 'deploy-recovery-v7') == (version == 6))
            require((required_profile == 'deploy-recovery-v8') == (version == 7))
            require((required_profile == 'deploy-recovery-v9') == (version == 8))
            require((required_profile == 'deploy-recovery-v10') == (version == 9))
            require((required_profile == BOND_RECOVERY_PROFILE) == (version == 10))
            require((required_profile == METAL_RECOVERY_PROFILE) == (version == 11))
            require((required_profile == CASH_REVIEW_RECOVERY_PROFILE) == (version == 12))
    runtime()
    return inventory


CONTRACT_PAYLOAD = [
    "deploy/backup-manifest.sql", "deploy/backup-snapshot.py", "deploy/verify-restore.py"
]

# Complete immutable source payloads are separate from executable recovery CORE.
# Old archives without this successor field retain their exact existing layout.
RETAINED_SOURCE_PAYLOADS = {
    "sources/retained.tar": "1f3a8539a796aa8fdedbc79153e449035f90a06d715c6b2e4c667caed019ae85",
    "sources/legacy0008.tar": "09ab46937e7da0f8cf6760bd245dd960242c541f7e136b269b3fd7db98c92bdb",
    "sources/legacy0007.tar": "f732a59390add4a7c5e538a5d04fde1b53ec6e026ee26f6a0da3e7ac00c6a312",
}

RETAINED_CLOSURE_SOURCE_PAYLOADS = {
    **RETAINED_SOURCE_PAYLOADS,
    'sources/portfolio0017.tar': '361a0fafbb6f1645d7beb9caeadb8bd46c85abc739d957dce7fc439b64eba248',
    'sources/portfolio0020.tar': '2ecec604674c7b18ef864b32883b9a6f67d42f9a3080b949b6e126dd47810291',
}


def retained_closure_sources(version):
    if version == 12:
        return {**retained_closure_sources(11),
                'sources/portfolio0033.tar': '3ebb75d1e8ed6f20d75218ba208d89d75e8f791a8656f54d2dba55fbb2ca7a52'}
    if version == 11:
        return {
            **retained_closure_sources(10),
            'sources/portfolio0031.tar': 'fbcbdf8e53aa51917c874b46323308aac0467867513ced60ff11c1a80e5c7924',
            'sources/portfolio0032.tar': 'd848043d379d51eab0e3ebfbe5072e5e8fb0a001d91f742437f30e02ac89dae9',
        }
    if version == 10:
        return {**retained_closure_sources(9),
                'sources/portfolio0029.tar': '840cbc2837ca25eb225205569da3e940f9c90e083bd1c5104324ad34c67569c4'}
    if version == 9:
        return {**retained_closure_sources(8),
                'sources/portfolio0028.tar': 'c98456565ef32d2f74170973232418223050791bed1e4f3e6e8c5c55f12686b2'}
    if version == 8:
        return {**RETAINED_CLOSURE_SOURCE_PAYLOADS, 'sources/portfolio0027.tar': 'c97958efd402c26a4e81452bda8019c066d977625ff12e5507dcf1d1fa3f9daf'}
    return RETAINED_CLOSURE_SOURCE_PAYLOADS


def verify_contract_inventory(inventory, expected):
    """Old immutable artifacts remain readable; successor metadata is exact."""
    if "schema_contract" in inventory:
        revisions = inventory["schema_contract"].get("revisions")
        version = inventory.get('portfolio_payload', {}).get('version')
        if version in range(3, 13):
            exact_revisions = ['0007','0008','0009','0010','0011','0012','0013','0014','0017','0020']
            exact_revisions.extend(CLOSURE_REVISIONS[:version - 2])
            require(inventory['schema_contract'] == {
                'revisions': exact_revisions,
                'payload_sha256': {name: expected[name] for name in CONTRACT_PAYLOAD},
            })
            return
        # Exact released v0.5.0 inventory; no prefix/range/latest acceptance.
        legacy = ["0007", "0008", "0009", "0010", "0011", "0012", "0013", "0014"]
        supported = [r for r in recovery_contract().SUPPORTED_REVISIONS if r not in CLOSURE_REVISIONS]
        require(revisions in (legacy, supported, [r for r in supported if r != '0020']))
        if '0020' in revisions:
            require(inventory.get('portfolio_payload', {}).get('version') == 2)
        if "portfolio_payload" in inventory:
            supported = [r for r in recovery_contract().SUPPORTED_REVISIONS if r not in CLOSURE_REVISIONS]
            if inventory['portfolio_payload']['version'] == 1:
                supported.remove('0020')
            require(revisions == supported)
        require(inventory["schema_contract"] == {
            "revisions": revisions,
            "payload_sha256": {name: expected[name] for name in CONTRACT_PAYLOAD},
        })


def verify_portfolio_inventory(inventory, expected):
    """An absent field is legacy; a present field has no permissive fallback."""
    if "portfolio_payload" in inventory:
        files = portfolio_payload_files(inventory)
        require(all(name in expected for name in files))
        payload = {'version': inventory['portfolio_payload']['version'], 'sha256':
                   {name: expected[name] for name in files}}
        if payload['version'] == 2:
            payload['revision'] = '0020'
        elif payload['version'] == 3:
            payload['revision'] = '0023'
            require(all(expected[name] == value for name, value in CLOSURE_SOURCE_SHA256.items()))
        elif payload['version'] == 4:
            payload['revision'] = '0024'
            require(all(expected[name] == value for name, value in REPORTED_HALT_SOURCE_SHA256.items()))
        elif payload['version'] == 5:
            payload['revision'] = '0025'
            pins = recovery_contract().CATALOG_SOURCE_SHA256
            require(all(expected[name] == value for name, value in pins.items()))
        elif payload['version'] == 6:
            payload['revision'] = '0026'
            pins = recovery_contract().CATALOG_FINANCE_SOURCE_SHA256
            require(all(expected[name] == value for name, value in pins.items()))
        elif payload['version'] == 7:
            payload['revision'] = '0027'
            pins = recovery_contract().CATALOG_NYSE_SOURCE_SHA256
            require(all(expected[name] == value for name, value in pins.items()))
        elif payload['version'] == 8:
            payload['revision'] = '0028'
            profiles = recovery_contract().DAILY_VALUE_SOURCE_PROFILES
            require(any(all(expected[name] == value for name, value in pins.items()) for pins in profiles))
        elif payload['version'] == 9:
            payload['revision'] = '0029'
            pins = recovery_contract().DIVIDEND_LAUNCH_SOURCE_SHA256
            require(all(expected[name] == value for name, value in pins.items()))
        elif payload['version'] == 10:
            payload['revision'] = '0031'
            profiles = recovery_contract().BOND_SOURCE_PROFILES
            require(any(all(expected[name] == value for name, value in pins.items()) for pins in profiles))
        elif payload['version'] in (11, 12):
            payload['revision'] = METAL_REVISIONS[payload['version'] - 11]
            contract = recovery_contract()
            profiles = (contract.METAL_SOURCE_SHA256,) if payload['version'] == 11 else contract.CASH_REVIEW_SOURCE_PROFILES
            require(any(all(expected[name] == value for name, value in pins.items()) for pins in profiles))
            source = require_metal_source_binding(inventory)
            require(source['compose_sha256'] == expected['docker-compose.prod.yml'])
        require(inventory['portfolio_payload'] == payload)


def bundle_package(output, units=False):
    output = synthetic_path(output, False)
    require(not output.exists())
    versions = runtime()
    tools = Path("/tmp/birja-test-tools/restic-0.19.1")
    require(digest(tools / "restic") == RESTIC_SHA)
    require(all(digest(tools / n) == h for n, h in PROVENANCE.items()))
    image_inspect(REGISTRY_REF)
    index_bytes, manifest_bytes = registry_manifests()
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        files = CORE + UNITS + PORTFOLIO_PAYLOAD_V1
        for name in files:
            src = HERE.parent / name
            require(src.is_file() and not src.is_symlink())
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copyfile(src, dest)
        source_helper = HERE.parent / "deploy/tests/portfolio-sources.py"
        source_payloads = {}
        if source_helper.is_file():
            source_spec = importlib.util.spec_from_file_location("retained_archive_sources", source_helper)
            source_module = importlib.util.module_from_spec(source_spec)
            source_spec.loader.exec_module(source_module)
            source_payloads = source_module.archive_payloads()
            require(set(source_payloads) == set(RETAINED_SOURCE_PAYLOADS))
            for name, data in source_payloads.items():
                require(hashlib.sha256(data).hexdigest() == RETAINED_SOURCE_PAYLOADS[name])
                destination = stage / name
                destination.parent.mkdir(mode=0o700, exist_ok=True)
                destination.write_bytes(data)
        for directory in ["tools", "images", "provenance"]:
            (stage / directory).mkdir(mode=0o700)
        shutil.copyfile(tools / "restic", stage / "tools/restic")
        for n in PROVENANCE:
            shutil.copyfile(tools / n, stage / "provenance" / n)
        (stage / "provenance/verified.json").write_text(
            json.dumps(
                {
                    "fingerprint": "CF8F18F2844575973F79D4E191A6868BD3F7A907",
                    "binary_sha256": RESTIC_SHA,
                    "compressed_sha256": "f415415624dcc452f2a02b8c33641791a8c6d6d3b65bbb3543fcf9a25151585c",
                    "signature": "GOODSIG VALIDSIG; verified 2026-11-02; official restic 0.19.1 linux amd64",
                },
                sort_keys=True,
            )
        )
        with (stage / "images/postgres.tar").open("wb") as f:
            run = subprocess.run(
                ["docker", "image", "save", "--platform", "linux/amd64", REGISTRY_REF],
                check=False,
                stdout=f,
                stderr=subprocess.DEVNULL,
                env=ENV,
                timeout=120,
            )
            require(run.returncode == 0)
        for name, data in zip(
            IMAGE_PROVENANCE, [index_bytes, manifest_bytes], strict=True
        ):
            (stage / name).write_bytes(data)
        with (stage / "images/postgres.tar").open("rb") as saved:
            verify_saved_image(saved, index_bytes, manifest_bytes)
        files = sorted(
            p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()
        )
        inventory = {
            "format": 1,
            "portfolio_payload": {"version": 1, "sha256":
                {name: digest(stage / name) for name in PORTFOLIO_PAYLOAD_V1}},
            "recovery_profile": "deploy-recovery-v2",
            "files": files,
            "units": UNITS,
            "image_id": IMAGE_ID,
            "registry_reference": REGISTRY_REF,
            "registry_index_digest": INDEX_DIGEST,
            "platform_manifest_digest": PLATFORM_DIGEST,
            "restic_sha256": RESTIC_SHA,
            "runtime": versions,
            "schema_contract": {
                "revisions": list(recovery_contract().SUPPORTED_REVISIONS),
                "payload_sha256": {name: digest(stage / name) for name in CONTRACT_PAYLOAD},
            },
        }
        if source_payloads:
            inventory["retained_source_payloads"] = RETAINED_SOURCE_PAYLOADS
        (stage / "INVENTORY.json").write_text(json.dumps(inventory, sort_keys=True))
        files.append("INVENTORY.json")
        (stage / "SHA256SUMS").write_text(
            "".join(digest(stage / n) + "  " + n + "\n" for n in sorted(files))
        )
        files.append("SHA256SUMS")
        with tarfile.open(output, "x", format=tarfile.USTAR_FORMAT) as t:
            for name in sorted(files):
                p = stage / name
                info = tarfile.TarInfo(name)
                info.size = p.stat().st_size
                info.mode = (
                    0o700 if name.endswith(".sh") or name == "tools/restic" else 0o600
                )
                with p.open("rb") as f:
                    t.addfile(info, f)
    output.chmod(0o600)
    sha = digest(output)
    record = output.with_suffix(output.suffix + ".sha256")
    require(not record.exists())
    record.write_text(sha + "\n")
    record.chmod(0o600)
    print("archive_sha256=" + sha)


def recovery_root(synthetic_root):
    if synthetic_root:
        root = synthetic_path(synthetic_root, False)
        require(root.name == "host")
        return root
    require(os.geteuid() == 0)
    return Path("/")


def _sync_directory(path):
    descriptor = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _activate_recovery_link(base, release, *, resumable=False):
    if resumable:
        # A previous interruption cannot strand a fixed pending link.
        with tempfile.TemporaryDirectory(prefix=".activate-", dir=base) as directory:
            link = Path(directory) / "current"
            link.symlink_to(release)
            os.replace(link, base / "current")
    else:
        link = base / ".current.tmp"
        require(not link.exists() and not link.is_symlink())
        link.symlink_to(release)
        os.replace(link, base / "current")
    _sync_directory(base)


def _verify_staged_bundle(archive, sha, release, inventory):
    private(release, True)
    require(digest(archive) == sha)
    with tarfile.open(archive, "r:") as bundle:
        members = tar_members(bundle)
        require(members == set(inventory["files"]) | {"SHA256SUMS", "INVENTORY.json"})
        sums = bundle.extractfile("SHA256SUMS").read()
    require(private(release / "SHA256SUMS").read_bytes() == sums)
    actual = set()
    for path in release.rglob("*"):
        private(path, directory=path.is_dir())
        if path.is_file():
            actual.add(path.relative_to(release).as_posix())
    require(actual == members)
    checksums = {}
    for line in sums.decode().splitlines():
        expected, name = line.split("  ")
        require(re.fullmatch(r"[a-f0-9]{64}", expected) and name not in checksums)
        require(name in members and name != "SHA256SUMS")
        require(digest(private(release / name)) == expected)
        checksums[name] = expected
    require(set(checksums) == members - {"SHA256SUMS"})
    require(json.loads(private(release / "INVENTORY.json").read_text()) == inventory)


def _extract_verified_release(archive, sha, root, inventory, *, staged=False):
    successor = successor_postgres(inventory)
    image = SUCCESSOR_RECOVERY_IMAGE if successor else RECOVERY_IMAGE
    config_id = SUCCESSOR_IMAGE_ID if successor else IMAGE_ID
    base = root / "var/lib/birja/recovery"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    private(base, True)
    releases = base / "releases"
    releases.mkdir(exist_ok=True, mode=0o700)
    private(releases, True)
    release = releases / sha
    if staged and release.exists():
        _verify_staged_bundle(archive, sha, release, inventory)
        loaded_recovery_image(successor=True)
        return release
    require(not release.exists() and not release.is_symlink())
    with tempfile.TemporaryDirectory(prefix=".install-", dir=releases) as tmp:
        stage = Path(tmp)
        with tarfile.open(archive, "r:") as t:
            tar_members(t)
            for member in t:
                dest = stage / member.name
                dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with dest.open("xb") as out, t.extractfile(member) as source:
                    shutil.copyfileobj(source, out)
                    dest.chmod(member.mode)
                    if staged:
                        out.flush()
                        os.fsync(out.fileno())
        if staged:
            _verify_staged_bundle(archive, sha, stage, inventory)
        # Verification precedes image load and every executable invocation.
        with (stage / "images/postgres.tar").open("rb") as f:
            result = subprocess.run(
                ["docker", "image", "load"],
                check=False,
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=ENV,
                timeout=120,
            )
            require(result.returncode == 0)
        engine_id = bind_recovery_image(**({"successor": True} if successor else {}))
        print(
            "recovery_image="
            + image
            + " engine_image_id="
            + engine_id
            + " config_digest="
            + config_id
            + " platform=linux/amd64 pull_fallback=false"
        )
        if staged:
            for directory in sorted({p.parent for p in stage.rglob("*")}, reverse=True):
                _sync_directory(directory)
        os.rename(stage, release)
        if staged:
            _sync_directory(releases)
        # TemporaryDirectory tolerates its renamed staging directory.
    return release


def bundle_stage(archive, sha, synthetic_root=None, *, required_profile=BOND_RECOVERY_PROFILE):
    """Verify and stage an explicit successor without changing the active path."""
    require(required_profile in STAGED_PROFILES)
    root = recovery_root(synthetic_root)
    inventory = bundle_verify(archive, sha, required_profile)
    return _extract_verified_release(archive, sha, root, inventory, staged=True)


def activate_staged(archive, sha, *, previous_sha, source_root, transition,
                    inherited_fd, synthetic_root=None, required_profile=BOND_RECOVERY_PROFILE,
                    same_stock_schema=False):
    """Private activation for the supervisor that verified the serving target.

    The supervisor supplies actual selected volume identities and readiness
    from this maintenance operation. No activation command accepts operator
    input directly. Both backup workers and the supervisor use the same lock.
    """
    require(required_profile in STAGED_PROFILES)
    version, revision, previous_profile, previous_version, previous_revision = STAGED_PROFILES[required_profile]
    if same_stock_schema:
        require(required_profile == CASH_REVIEW_RECOVERY_PROFILE)
        previous_profile, previous_version, previous_revision = required_profile, version, revision
    root = recovery_root(synthetic_root)
    producer = backup_module()
    require(type(inherited_fd) is str)
    lock = root.parent / 'operation.lock' if synthetic_root else Path('/var/lock/birja-deploy.lock')
    with producer.acquire_operation_lock(lock, inherited_fd):
        require(re.fullmatch(r"[a-f0-9]{64}", previous_sha) and previous_sha != sha)
        inventory = bundle_verify(archive, sha, required_profile)
        base = private(root / "var/lib/birja/recovery", True)
        releases = private(base / "releases", True)
        release = releases / sha
        _verify_staged_bundle(archive, sha, release, inventory)
        loaded_recovery_image(successor=True)
        previous = releases / previous_sha
        pointer = base / "current"
        require(pointer.is_symlink() and pointer.lstat().st_uid == os.geteuid())
        require(pointer.readlink() in (previous, release))
        private(previous, True)
        previous_inventory = json.loads(private(previous / "INVENTORY.json").read_text())
        require(previous_inventory.get("recovery_profile") == previous_profile)
        payload = previous_inventory.get("portfolio_payload", {})
        require((payload.get("version"), payload.get("revision")) == (previous_version, previous_revision))
        require(set(transition) == {"source_release", "source_revision", "serving_ready",
                                    "writes_may_have_started", "volumes", "backup_config_sha256"})
        require(transition["source_revision"] == revision and transition["serving_ready"] is True)
        require(transition["writes_may_have_started"] is True)
        require(re.fullmatch(r"[a-f0-9]{40}", transition["source_release"]))
        closure_source(Path(source_root).resolve(strict=True), revision=revision, allow_successor=False)
        if required_profile in (METAL_RECOVERY_PROFILE, CASH_REVIEW_RECOVERY_PROFILE):
            expected_source = require_metal_source_binding(inventory)
            require(expected_source['commit'] == transition["source_release"])
            paths = CORE + UNITS + portfolio_payload_files(inventory) + [SUCCESSOR_COMPOSE]
            require(verified_metal_checkout(source_root, paths) == expected_source)
            require(all(digest(Path(source_root) / name) == digest(release / name) for name in paths))
        bindings_path = private(root / "etc/birja/datastore-bindings.json")
        require(bindings_path.stat().st_size <= 8192)
        bindings = producer.strict_json(bindings_path.read_text())
        config_args = ["--synthetic", str(root.parent / "backup.env")] if synthetic_root else []
        config = producer.load_config(config_args)
        require(config["release"] == transition["source_release"])
        require(str(bindings_path) in config["recovery_files"])
        require(producer.config_digest(config) == transition["backup_config_sha256"])
        require(set(bindings) == {"format", "project", "volumes"} and bindings["format"] == 1)
        require(bindings["project"] == config["source_project"])
        require(set(bindings["volumes"]) == {"pgdata", "redisdata"})
        candidates = {key: pair["candidate"] for key, pair in bindings["volumes"].items()}
        require(candidates == transition["volumes"])
        require(len({volume["name"] for volume in candidates.values()}) == 2)
        if pointer.readlink() != release:
            _activate_recovery_link(base, release, resumable=True)
        require(pointer.readlink() == release and pointer.resolve(strict=True) == release)
        return release


def bundle_install(archive, sha, synthetic_root=None, required_profile=None):
    root = recovery_root(synthetic_root)
    inventory = bundle_verify(archive, sha, required_profile)
    require(inventory.get("recovery_profile") not in STAGED_PROFILES)
    release = _extract_verified_release(archive, sha, root, inventory)
    base = release.parent.parent
    bindir = root / "usr/local/sbin"
    bindir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, script in [
        ("birja-backup", "backup.sh"),
        ("birja-backup-status", "backup-status.sh"),
        ("birja-restore-check", "restore-check.sh"),
    ]:
        p = bindir / name
        content = (
            '#!/bin/bash\nset -Eeuo pipefail\numask 077\nexec /bin/bash "'
            + str(base / "current/deploy" / script)
            + '" "$@"\n'
        )
        if name == "birja-backup":
            content = (
                '#!/bin/bash\nset -Eeuo pipefail\numask 077\nexec /usr/bin/python3 "'
                + str(base / "current/deploy/backup-quota.py")
                + '" "$@"\n'
            )
        temp = bindir / ("." + name + ".tmp")
        require(not temp.exists() and not temp.is_symlink())
        temp.write_text(content)
        temp.chmod(0o700)
        os.replace(temp, p)
    _activate_recovery_link(base, release)
    print("installed=true archive_sha256=" + sha)


def bundle(args):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["package", "verify", "install", "stage"])
    p.add_argument("--archive")
    p.add_argument("--sha")
    p.add_argument("--output")
    p.add_argument("--synthetic-root")
    p.add_argument("--include-units", action="store_true")
    p.add_argument("--require-profile", choices=RECOVERY_PROFILES)
    a = p.parse_args(args)
    if a.mode == "package":
        require(a.output and not a.archive and not a.sha and not a.synthetic_root)
        require(not a.require_profile)
        bundle_package(a.output, a.include_units)
    else:
        require(a.archive and a.sha and not a.output and not a.include_units)
        if a.mode == "verify":
            require(not a.synthetic_root)
            bundle_verify(a.archive, a.sha, a.require_profile)
            print("bundle_verified=true")
        elif a.mode == "stage":
            require(a.require_profile in STAGED_PROFILES)
            release = bundle_stage(a.archive, a.sha, a.synthetic_root, required_profile=a.require_profile)
            print(f"staged=true archive_sha256={release.name}")
        else:
            bundle_install(a.archive, a.sha, a.synthetic_root, a.require_profile)


def backup_module():
    spec = importlib.util.spec_from_file_location(
        "backup_private", HERE / "backup-snapshot.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compose(project="birja-ops-test", *, successor=False):
    require(project in {"birja-ops-test", "birja-restore-check"})
    path = HERE.parent / "docker-compose.ops-test.yml"
    require(digest(path) == COMPOSE_SHA)
    files = ["-f", str(path)]
    if successor:
        override = HERE.parent / SUCCESSOR_COMPOSE
        require(digest(override) == SUCCESSOR_COMPOSE_SHA)
        files += ["-f", str(override)]
    return ["/usr/bin/docker", "compose", "--env-file", "/dev/null", "-p", project, *files]


def installed_successor(*, synthetic=False):
    inventory = HERE.parent / "INVENTORY.json"
    override = HERE.parent / SUCCESSOR_COMPOSE
    if not inventory.is_file():
        # Source-only synthetic fixtures may exercise the historical reader.
        # An installed patched bundle always requires its verified inventory.
        require(not override.exists() or (synthetic and (HERE.parent / ".git").exists()))
        return False
    successor = successor_postgres(json.loads(private(inventory).read_text()))
    require(override.is_file() == successor)
    return successor


def successor_options(dc):
    return {"successor": True} if str(HERE.parent / SUCCESSOR_COMPOSE) in dc else {}


ENV = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"}


def call(argv, data=None, timeout=120):
    r = subprocess.run(
        argv, check=False, input=data, capture_output=True, env=ENV, timeout=timeout
    )
    require(r.returncode == 0)
    return r.stdout


def sql(dc, query, db=CLONE):
    require(db in {CLONE, "birja_source_test", "birja_ops_test"})
    return call(
        dc
        + [
            "exec",
            "-T",
            "postgres",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "birja_migrator" if db == CLONE else BOOT,
            "-d",
            db,
        ],
        query.encode(),
    )


def recovery_config(dc):
    config = json.loads(call(dc + ["config", "--format", "json"]))
    require(set(config["services"]) == {"postgres"} and not config.get("volumes"))
    s = config["services"]["postgres"]
    require(not s.get("ports") and not s.get("volumes") and not s.get("privileged"))
    image = SUCCESSOR_RECOVERY_IMAGE if successor_options(dc) else RECOVERY_IMAGE
    require(s["image"] == image and s["pull_policy"] == "never")
    require(
        len(config["networks"]) == 1
        and all(n.get("internal") is True for n in config["networks"].values())
    )
    return s


def start_recovery(dc):
    recovery_config(dc)
    loaded_recovery_image(**successor_options(dc))
    call(dc + ["up", "-d", "--wait", "--pull", "never"])


def check_running(dc):
    s = recovery_config(dc)
    image_options = successor_options(dc)
    engine_id = loaded_recovery_image(**image_options)
    ids = call(dc + ["ps", "-q", "postgres"]).decode().split()
    require(len(ids) == 1)
    inspected = json.loads(call(["/usr/bin/docker", "inspect", ids[0]]))[0]
    require(inspected["Image"] == engine_id)
    require(inspected["Platform"] == "linux")
    require(image_inspect(inspected["Image"], **image_options) == engine_id)
    print(
        "recovery_running_image_id="
        + engine_id
        + " config_digest="
        + (SUCCESSOR_IMAGE_ID if image_options else IMAGE_ID)
        + " resolved_image="
        + s["image"]
        + " platform=linux/amd64 pull_policy=never"
    )
    require(not inspected["HostConfig"]["Privileged"])
    require(
        not inspected["HostConfig"].get("Binds")
        and not inspected["HostConfig"].get("PortBindings")
    )
    mounts = inspected["Mounts"]
    require(
        not mounts
        and inspected["HostConfig"]["Tmpfs"]
        == {"/var/lib/postgresql": "size=1073741824,uid=70,gid=70,mode=0750"}
    )
    networks = inspected["NetworkSettings"]["Networks"]
    require(len(networks) == 1)
    network = json.loads(
        call(["/usr/bin/docker", "network", "inspect", next(iter(networks))])
    )[0]
    require(network["Internal"] is True)


_RETAINED_CONTRACTS = {}


def recovery_contract(revision=None):
    """Retained authority is imported only from its complete fixed source."""
    lane = {'0017': 'portfolio0017', '0020': 'portfolio0020', '0029': 'portfolio0029',
            '0031': 'portfolio0031', '0033': 'portfolio0033'}.get(revision)
    if lane:
        archive = HERE.parent / ('sources/' + lane + '.tar')
        if archive.exists():
            require(archive.is_file() and not archive.is_symlink())
            require(digest(archive) == retained_closure_sources(12)['sources/' + lane + '.tar'])
            if lane not in _RETAINED_CONTRACTS:
                directory = tempfile.TemporaryDirectory(prefix='birja-retained-contract-')
                with tarfile.open(archive, 'r:') as source:
                    for member in source.getmembers():
                        require(member.isfile() or member.isdir() or member.issym())
                        require(not Path(member.name).is_absolute() and '..' not in Path(member.name).parts)
                        if member.issym():
                            target = Path(directory.name) / Path(member.name).parent / member.linkname
                            require(not Path(member.linkname).is_absolute() and
                                    target.resolve().is_relative_to(Path(directory.name)))
                    source.extractall(directory.name, filter='data')
                path = Path(directory.name) / 'deploy/backup-snapshot.py'
                spec = importlib.util.spec_from_file_location('fixed_' + lane + '_contract', path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module._retained_directory = directory
                _RETAINED_CONTRACTS[lane] = module
            return _RETAINED_CONTRACTS[lane]
    if revision in ('0029', '0031', '0033'):
        # A successor installation must carry the applicable original authority.
        inventory = HERE.parent / 'INVENTORY.json'
        if inventory.is_file():
            profile = json.loads(private(inventory).read_text()).get('recovery_profile')
            require(profile != CASH_REVIEW_RECOVERY_PROFILE)
            require(revision == '0033' or profile != METAL_RECOVERY_PROFILE)
            require(revision != '0029' or profile != BOND_RECOVERY_PROFILE)
    spec = importlib.util.spec_from_file_location("recovery_contract", HERE / "backup-snapshot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def canonical(dc, db=CLONE):
    revision = sql(dc, "SELECT version_num FROM alembic_version ORDER BY version_num;", db).decode().strip()
    contract = recovery_contract(revision)
    if revision in CLOSURE_REVISIONS:
        closure_source(revision=revision, allow_successor=True)
    elif revision == '0020':
        management_source(contract.HERE.parent / 'backend')
    return json.loads(
        sql(
            dc,
            "SET TIME ZONE 'UTC';\n" + contract.schema_guard_sql(revision) + contract.manifest_sql(revision),
            db,
        )
    )


def verify(dc, manifest, *, quarantined=True):
    contract = recovery_contract(manifest['revision'])
    contract.validate_manifest(manifest)
    actual = canonical(dc)
    if manifest['revision'] in ('0017', '0020', *CLOSURE_REVISIONS):
        contract.validate_manifest(actual, quarantined=quarantined)
        if manifest['revision'] in CLOSURE_REVISIONS:
            closure_evidence_matches(actual, manifest)
        else:
            keys = ['tables','financial','revision','schema','portfolio_state','identity_state']
            if manifest['revision'] == '0020':
                keys.append('management_state')
            for key in keys:
                require(actual[key] == manifest[key])
        for table in contract.identity_tables(manifest['revision']):
            # Fixed identifiers only; never execute a manifest-provided name.
            require(sql(dc, "SELECT last_value + CASE WHEN is_called THEN 1 ELSE 0 END > "
                "(SELECT coalesce(max(id),0) FROM public."+table+") FROM public."+table+"_id_seq;").strip() == b't')
        print('equality=true invariants=true identities=true')
        return
    contract.validate_manifest(actual,quarantined=quarantined and manifest['revision']=='0014')
    if manifest['revision'] in ('0012','0013','0014'):
        require(actual['resolution_authority'] == manifest['resolution_authority'])
    if manifest['revision'] in ('0013','0014'):
        require(actual['execution_authority'] == manifest['execution_authority'])
    if manifest['revision']=='0014':
        expected=json.loads(json.dumps(manifest['dividend_authority']))
        if quarantined:
            for function in expected['functions']:
                function['acl']=[]
        require(actual['dividend_authority']==expected)
    require(
        all(
            actual[k] == manifest[k]
            for k in ["tables", "financial", "revision", "schema"]
        )
    )
    require(
        all(
            actual["financial"][k] == 0
            for k in ["negative_cash", "fractional_cents", "negative_holdings"]
        )
    )
    # Compare complete constraint/index definitions against the reviewed schema
    # captured independently by fixture tests; additionally require core invariants.
    constraints = sql(
        dc,
        "SELECT count(*) FROM pg_constraint WHERE connamespace='public'::regnamespace AND contype='f' AND convalidated;",
    ).strip()
    stock = manifest["revision"] in ("0009", "0010", "0011", "0012", "0013", "0014")
    require(constraints == (b"55" if manifest['revision']=='0014' else b"43" if manifest['revision']=='0013' else b"40" if manifest["revision"] in ('0011','0012') else b"10" if stock else b"8"))
    if manifest["revision"] in ('0011','0012','0013','0014'):
        require(actual["identity_state"] == manifest["identity_state"])
    require(
        sql(
            dc,
            "SELECT count(*) FROM pg_index WHERE indrelid IN (SELECT oid FROM pg_class WHERE relnamespace='public'::regnamespace) AND (NOT indisvalid OR NOT indisready);",
        ).strip()
        == b"0"
    )
    expected = (
        "pk_trades" if manifest["revision"] == "0007" else "ix_trades_user_created_id"
    )
    require(sql(dc, f"SELECT to_regclass('{expected}') IS NOT NULL;").strip() == b"t")
    names = {c[1] for c in actual["schema"]["constraints"]}
    require(
        {
            "ck_accounts_cash_cents",
            "ck_accounts_cash_non_negative",
            "ck_holdings_quantity_non_negative",
            "uq_holdings_user_coin",
            "uq_trades_user_idempotency_key",
        }
        <= names
    )
    # Check identity progression without consuming sequence values. MVCC sequence
    # state need not equal the source; every future generated id must be safe.
    identities = contract.identity_tables(manifest["revision"])
    for table in identities:
        sequence = f"{table}_id_seq"
        require(
            sql(
                dc,
                f"SELECT pg_get_serial_sequence('public.{table}','id')='public.{sequence}' "
                f"AND (CASE WHEN is_called THEN last_value+1 ELSE last_value END) "
                f"> coalesce((SELECT max(id) FROM {table}),0) FROM {sequence};",
            ).strip()
            == b"t"
        )
    print("equality=true invariants=true identities=true")


def restore_resolution_authority(dc, revision='0012'):
    """Restore ONLY the reviewed0012 allowlist, while the clone is quarantined.

    pg_restore --no-owner/--no-acl remains necessary for restricted clone
    ownership. It cannot be used to infer that SECURITY DEFINER authority was
    restored. Authenticate the exact reviewed function before the fixed grants.
    No manifest SQL or source role name is executed.
    """
    contract = recovery_contract()
    definition = json.loads(sql(dc, "SELECT to_json(pg_get_functiondef('" + contract.RESOLUTION_SIGNATURE + "'::regprocedure))"))
    require(hashlib.sha256(definition.encode()).hexdigest() == contract.RESOLUTION_FUNCTION_SHA256)
    require(sql(dc,"SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='" + contract.RESOLUTION_SIGNATURE + "'::regprocedure").strip() == b'birja_migrator')
    # A fresh recovery server has no operator role. Only the existing trusted
    # bootstrap connection may preprovision this fixed role; the clone owner
    # remains restricted. Existing unsafe attributes/memberships are refused.
    sql(dc,"""DO $$ BEGIN
      IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='birja_action_operator') THEN
        CREATE ROLE birja_action_operator NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB
          NOCREATEROLE NOREPLICATION NOBYPASSRLS;
      END IF;
      IF EXISTS(SELECT FROM pg_roles WHERE rolname='birja_action_operator' AND
          (rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole
           OR rolreplication OR rolbypassrls)) OR
        EXISTS(SELECT FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles
           WHERE rolname='birja_action_operator')) OR
        EXISTS(SELECT FROM pg_roles r WHERE r.rolname IN
          ('birja_app','birja_scheduler','birja_migrator') AND
          pg_has_role(r.oid,'birja_action_operator','MEMBER')) THEN
        RAISE EXCEPTION 'unsafe restored operator boundary';
      END IF;
    END $$;""", "birja_ops_test")
    sql(dc,"REVOKE ALL ON FUNCTION " + contract.RESOLUTION_SIGNATURE + " FROM PUBLIC;\n"
        "GRANT EXECUTE ON FUNCTION " + contract.RESOLUTION_SIGNATURE + " TO birja_action_operator;\n"
        "GRANT USAGE ON SCHEMA public TO birja_action_operator;\n"
        "GRANT SELECT(id,symbol,asset_class,is_active,sort_order) ON public.coins TO birja_action_operator;\n"
        "GRANT SELECT ON " + ','.join('public.'+table for table in sorted([*contract.ACTION_COLUMNS,*contract.STOCK_COLUMNS])) + " TO birja_action_operator;")
    authority=json.loads(sql(dc,"SELECT " + contract.resolution_authority_sql()))
    contract.validate_resolution_authority(authority, revision)


def restore_execution_authority(dc, revision='0013'):
    """Reconstruct only fixed reviewed ACLs inside the quarantined clone.

    Never execute definitions or grants supplied by the manifest. Authenticate
    both independently pinned bodies and owners before adding fixed grants.
    Runtime roles are NOLOGIN here; the clone has no application connection.
    """
    contract = recovery_contract()
    for name, signature in (
        ('check_stock_fill_integrity','public.check_stock_fill_integrity()'),
        ('assert_stock_execution_current','public.assert_stock_execution_current(bigint,bigint,jsonb)'),
    ):
        definition = json.loads(sql(dc,"SELECT to_json(pg_get_functiondef('"+signature+"'::regprocedure))"))
        require(hashlib.sha256(definition.encode()).hexdigest() == contract.EXECUTION_FUNCTIONS[name])
        require(sql(dc,"SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='"+signature+"'::regprocedure").strip()==b'birja_migrator')
    sql(dc,"""DO $$ DECLARE n text; BEGIN
      FOREACH n IN ARRAY ARRAY['birja_app','birja_scheduler'] LOOP
        IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=n) THEN
          EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',n);
        END IF;
        IF EXISTS(SELECT FROM pg_roles WHERE rolname=n AND
          (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
          RAISE EXCEPTION 'unsafe restored runtime role'; END IF;
      END LOOP; END $$;""",'birja_ops_test')
    sql(dc,"""REVOKE ALL ON FUNCTION public.check_stock_fill_integrity() FROM PUBLIC;
      REVOKE ALL ON FUNCTION public.assert_stock_execution_current(bigint,bigint,jsonb) FROM PUBLIC;
      REVOKE ALL ON stock_fill_facts,stock_status_evidence FROM PUBLIC;
      GRANT SELECT,INSERT ON stock_fill_facts TO birja_app;
      GRANT SELECT ON stock_status_evidence TO birja_app;
      GRANT SELECT,INSERT,UPDATE ON stock_status_evidence TO birja_scheduler;
      GRANT EXECUTE ON FUNCTION public.assert_stock_execution_current(bigint,bigint,jsonb) TO birja_app;""")
    authority=json.loads(sql(dc,'SELECT '+contract.execution_authority_sql()))
    contract.validate_execution_authority(authority, revision)


def dividend_pregrant_structure(dc):
    """Read only pinned0014 structure before any role/grant reconstruction.

    A genuinely fresh cluster has no resolution operator yet. Its name-based
    privilege lookups cannot run at this boundary. Replace only that exact
    trusted fragment, fail closed on dispatch drift, and expose no partial
    authority object to callers. Full canonical verification remains mandatory
    after all independently authenticated reconstruction helpers complete.
    """
    contract=recovery_contract()
    query=contract.manifest_sql('0014')
    resolution=contract.resolution_authority_sql()
    require(query.count(resolution)==1)
    query=query.replace(resolution,'NULL',1)
    actual=json.loads(sql(dc,"SET TIME ZONE 'UTC';\n"+
        contract.schema_guard_sql('0014')+query))
    return {'schema':actual['schema'],
        'triggers':actual['execution_authority']['triggers']}


def restore_dividend_authority(dc):
    """Authenticate no-ACL restore before changes; NEVER enable payout calls.

    The source manifest is validated separately before pg_restore. Because
    --no-acl deliberately omits its ACLs, only the known default PUBLIC EXECUTE
    state is accepted here. Unexpected grants cannot be repaired into validity.
    All four complete declarations and independently pinned bodies precede any
    clone role/grant reconstruction. The clone remains disconnected from apps.
    """
    contract=recovery_contract()
    authority=json.loads(sql(dc,'SELECT '+contract.dividend_authority_sql()))
    contract.validate_dividend_functions(authority['functions'],acl_mode='no_acl')
    contract.validate_dividend_role_boundary(authority,allow_missing_runtime=True)
    require(authority['owners']==[[name,'birja_migrator'] for name in sorted(
        [*contract.DIVIDEND_COLUMNS,*[t+'_id_seq' for t in contract.DIVIDEND_COLUMNS]])])
    actual=dividend_pregrant_structure(dc)
    require(hashlib.sha256(json.dumps(actual['schema'],sort_keys=True,separators=(',',':')).encode()).hexdigest()==contract.DIVIDEND_SCHEMA_SHA256)
    require(hashlib.sha256(json.dumps(actual['triggers'],sort_keys=True,separators=(',',':')).encode()).hexdigest()==contract.DIVIDEND_TRIGGERS_SHA256)
    sql(dc,"""DO $$ DECLARE n text; BEGIN
      FOREACH n IN ARRAY ARRAY['birja_app','birja_scheduler'] LOOP
        IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=n) THEN
          EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',n);
        END IF;
        IF EXISTS(SELECT FROM pg_roles WHERE rolname=n AND
          (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
          RAISE EXCEPTION 'unsafe restored runtime role'; END IF;
      END LOOP; END $$;""",'birja_ops_test')
    for signature,*_ in contract.DIVIDEND_FUNCTIONS.values():
        sql(dc,'REVOKE ALL ON FUNCTION '+signature+' FROM PUBLIC,birja_app,birja_scheduler;')
    sql(dc,"""REVOKE ALL ON stock_dividend_payments,stock_dividend_decisions FROM PUBLIC,birja_app,birja_scheduler;
      GRANT SELECT ON stock_dividend_payments,stock_dividend_decisions TO birja_app,birja_scheduler;
      REVOKE ALL ON SEQUENCE stock_dividend_payments_id_seq,stock_dividend_decisions_id_seq FROM PUBLIC,birja_app,birja_scheduler;""")
    contract.validate_dividend_authority(json.loads(sql(dc,'SELECT '+contract.dividend_authority_sql())),quarantined=True)


def restore_portfolio_authority(dc):
    """Authenticate a no-owner/no-ACL isolated0017 clone before fixed grants.

    No function body, role, grant or identifier is selected by an archive. The
    clone has no public CONNECT. Fresh fixed NOLOGIN roles are preprovisioned
    only by the trusted ops connection; unsafe existing attributes/memberships
    are refused, never repaired. Economic definer EXECUTE stays quarantined.
    """
    contract = recovery_contract('0017')
    sql(dc, """DO $$ DECLARE n text; BEGIN
      FOREACH n IN ARRAY ARRAY['birja_app','birja_scheduler','birja_action_operator'] LOOP
        IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=n) THEN
          EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',n);
        END IF;
        IF EXISTS(SELECT FROM pg_roles WHERE rolname=n AND
          (rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
        OR EXISTS(SELECT FROM pg_auth_members m JOIN pg_roles a ON a.oid=m.roleid
          JOIN pg_roles b ON b.oid=m.member WHERE a.rolname=n OR b.rolname=n)
        THEN RAISE EXCEPTION 'unsafe restored portfolio role'; END IF;
      END LOOP; END $$;""", 'birja_ops_test')
    actual = canonical(dc)
    require(contract.canonical_hash(actual['schema']) == contract.PORTFOLIO_SCHEMA_SHA256)
    require(contract.canonical_hash(actual['portfolio_authority']) == contract.PORTFOLIO_NO_ACL_SHA256)
    # Validate the data/identity shape without disguising the no-ACL boundary
    # as an admitted source. Full quarantined admission runs after fixed grants.
    authority = actual['portfolio_authority']
    source_functions = {row['signature']: row for row in authority['functions']}
    require(len(source_functions) == 10)
    for signature in source_functions:
        # Hash authentication above establishes these fixed catalogue names.
        require(signature in contract.PORTFOLIO_SIGNATURES)
    revokes = ''.join('REVOKE ALL ON FUNCTION public.'+signature+
        ' FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;\n'
        for signature in sorted(contract.PORTFOLIO_SIGNATURES))
    sql(dc, revokes + contract.PORTFOLIO_RESTORE_GRANTS + """
      REVOKE ALL ON FUNCTION public.apply_stock_dividend(bigint,bigint,text,text),
        public.record_stock_dividend_hold(bigint,text),public.lock_stock_portfolio_roots(bigint)
        FROM birja_scheduler;
    """)
    contract.validate_manifest(canonical(dc), quarantined=True)


def restore_management_authority(dc):
    """Authenticate fixed0020 noACL state before transactionally rebuilding ACLs."""
    contract = recovery_contract('0020')
    management_source(contract.HERE.parent / 'backend')
    actual = canonical(dc)
    require(actual['revision'] == '0020')
    require(contract.canonical_hash(actual['schema']) == contract.MANAGEMENT_SCHEMA_SHA256)
    require(contract.canonical_hash(actual['portfolio_authority']) == contract.MANAGEMENT_NO_ACL_SHA256)
    require(actual['management_contract']['acl'] == contract.MANAGEMENT_NO_ACL_PRIVILEGES_SHA256)
    require(actual['management_contract']['unsafe'] == 0)
    require(actual['management_contract']['catalogue'] == '535cacb140a3a1753b5cf27e2eadcb80bc272a9b12772defd3936a3edc6c2209')
    require(set(actual['tables']) == set(contract.contract_columns('0020')))
    state = actual['management_state']
    require(set(state) == {'invalid', 'creations', 'initializations'})
    require(all(type(v) is int and v >= 0 for v in state.values()) and state['invalid'] == 0)
    require(state['creations'] == actual['tables']['portfolio_creations']['count'])
    require(state['initializations'] == actual['tables']['portfolio_initializations']['count'] == actual['tables']['users']['count'])
    states = actual['identity_state']
    require([r[0] for r in states] == contract.identity_tables('0020'))
    for _, last, called in states:
        require(type(last) is int and 1 <= last <= 9223372036854775807 and type(called) is bool)
    require(actual['portfolio_state']['invalid'] == 0 and actual['stock_invalid'] == 0)
    require(all(actual['financial'][key] == 0 for key in ('negative_cash','fractional_cents','negative_holdings')))
    bootstrap = contract.management_bootstrap()
    # Every catalogue identifier/body was authenticated above. Revoke all
    # seventeen exact signatures, including validators/triggers and economic
    # definers, before granting the reviewed runtime profile in one transaction.
    signatures = sorted(row['signature'] for row in actual['portfolio_authority']['functions'])
    require(len(signatures) == 17 and len(set(signatures)) == 17)
    revokes = ''.join('REVOKE ALL ON FUNCTION public.' + signature +
        ' FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;\n'
        for signature in signatures)
    quarantine = """
      REVOKE EXECUTE ON FUNCTION public.create_portfolio(bigint,uuid,text,text),
        public.initialize_portfolio(bigint),
        public.update_portfolio_metadata(bigint,bigint,text,text,boolean,boolean) FROM birja_app;
      REVOKE EXECUTE ON FUNCTION public.apply_stock_dividend(bigint,bigint,text,text),
        public.record_stock_dividend_hold(bigint,text),public.lock_stock_portfolio_roots(bigint)
        FROM birja_scheduler;
    """
    sql(dc, 'BEGIN;\n' + revokes + bootstrap.PREFLIGHT_SQL + bootstrap.GRANTS_SQL + quarantine + '\nCOMMIT;')
    contract.validate_manifest(canonical(dc), quarantined=True)


def closure_evidence_matches(actual, expected):
    """Compare immutable source evidence, never a reconstructed expectation."""
    revision = expected['revision']
    for key in ('tables', 'identity_state', 'financial', 'schema', 'revision',
                'portfolio_state', 'management_state', 'closure_state', 'stock_invalid'):
        require(actual[key] == expected[key])
    if revision in CATALOG_REVISIONS:
        require(actual['catalog_active_generation'] == expected['catalog_active_generation'])
    if revision in CATALOG_FINANCE_REVISIONS:
        require(actual['catalog_finance_invalid'] == expected['catalog_finance_invalid'])
    if revision in DAILY_REVISIONS:
        require(actual['daily_value_state'] == expected['daily_value_state'])
    if revision in LAUNCH_REVISIONS:
        require(actual['dividend_launch_policy'] == expected['dividend_launch_policy'])
    if revision in BOND_REVISIONS:
        require(actual['bond_invalid'] == expected['bond_invalid'])
    if revision in METAL_REVISIONS:
        require(actual['metal_invalid'] == expected['metal_invalid'])


def restore_closure_authority(dc, manifest):
    """Authenticate exact no-ACL evidence before regranting runtime roles."""
    revision = manifest['revision']
    require(revision in CLOSURE_REVISIONS)
    closure_source(revision=revision, allow_successor=True)
    contract = recovery_contract(revision)
    contract.validate_manifest(manifest)
    bootstrap = contract.closure_bootstrap(revision)
    preflight = getattr(bootstrap, 'PREFLIGHT_' + revision + '_SQL')
    actual = canonical(dc)
    require(actual['revision'] == revision)
    require(actual['closure_contract']['catalogue'] == manifest['closure_contract']['catalogue'])
    # pg_restore --no-acl can leave the built-in PUBLIC function default. Only
    # that finite permission is normalized; unexpected non-owner ACLs refuse.
    privilege_query = "SELECT coalesce(json_agg(v ORDER BY v::text),'[]'::json) FROM ("
    grants = json.loads(sql(dc, privilege_query + bootstrap.ACL_SQL.split('FROM (', 1)[1]))
    signatures = {r['signature'] for r in manifest['portfolio_authority']['functions']}
    expected_functions = {'0026': 26, '0027': 26, '0028': 28, '0029': 31,
                          '0031': 39, '0033': 44, '0034': 45}.get(revision, 21)
    require(len(signatures) == expected_functions)
    require(all(row in [['routine', signature, 'PUBLIC', 'EXECUTE', False]
                        for signature in signatures] for row in grants))
    require(sql(dc, "SELECT count(*) FROM pg_default_acl d,LATERAL aclexplode(d.defaclacl) x "
                "WHERE d.defaclrole='birja_migrator'::regrole AND x.grantee<>d.defaclrole;").strip() == b'0')
    normalized = json.loads(json.dumps(actual))
    for function in normalized['portfolio_authority']['functions']:
        require(function['acl'] in ([], [['PUBLIC', 'EXECUTE', False]]))
        function['acl'] = []
    normalized['closure_contract']['acl'] = contract.CLOSURE_EMPTY_ACL_SHA256
    normalized['closure_contract']['defaults'] = contract.CLOSURE_EMPTY_ACL_SHA256
    normalized['management_contract']['acl'] = contract.CLOSURE_EMPTY_ACL_SHA256
    contract.validate_manifest(normalized, quarantined=True)
    closure_evidence_matches(normalized, manifest)
    if revision in METAL_REVISIONS:
        # Only the already authenticated clone may use the normalized empty
        # pair. Normal runtime and migration admission remain unchanged.
        acl = getattr(bootstrap, 'ACL_' + revision + '_SHA256')
        active = f"('{acl}','{bootstrap.DEFAULT_ACL_0023_SHA256}')"
        empty = contract.CLOSURE_EMPTY_ACL_SHA256
        require(preflight.count(active) == 1)
        preflight = preflight.replace(active, f"{active},\n  ('{empty}','{empty}')", 1)
    defaults = ''.join('ALTER DEFAULT PRIVILEGES FOR ROLE birja_migrator' + scope +
                       ' REVOKE ALL ON ' + kind +
                       ' FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;\n'
                       for scope in ('', ' IN SCHEMA public')
                       for kind in ('TABLES', 'SEQUENCES', 'FUNCTIONS'))
    sql(dc, 'BEGIN; REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;\n' +
        defaults + preflight + '\nCOMMIT;')
    quarantined = canonical(dc)
    contract.validate_manifest(quarantined, quarantined=True)
    closure_evidence_matches(quarantined, manifest)
    if revision in METAL_REVISIONS:
        grants_sql = getattr(bootstrap, 'GRANTS_' + revision + '_SQL')
    elif revision == '0031':
        grants_sql = bootstrap.GRANTS_0031_SQL
    elif revision == '0029':
        grants_sql = bootstrap.GRANTS_0029_SQL
    elif revision == '0028':
        grants_sql = bootstrap.GRANTS_0028_SQL
    elif revision in CATALOG_FINANCE_REVISIONS:
        grants_sql = bootstrap.GRANTS_0026_SQL
    elif revision == '0025':
        grants_sql = bootstrap.GRANTS_0025_SQL
    else:
        grants_sql = bootstrap.GRANTS_0023_SQL
    sql(dc, 'BEGIN;\n' + preflight + grants_sql + '\nCOMMIT;')
    final = canonical(dc)
    contract.validate_manifest(final)
    closure_evidence_matches(final, manifest)


@contextlib.contextmanager
def restored(dc, dump, *, manifest=None):
    created = False
    try:
        call(dc + ["exec", "-T", "postgres", "pg_restore", "--list"], dump)
        require(
            sql(
                dc,
                f"SELECT NOT EXISTS(SELECT FROM pg_database WHERE datname='{CLONE}');",
                "birja_ops_test",
            ).strip()
            == b"t"
        )
        sql(
            dc,
            "DO $$BEGIN IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='birja_migrator') THEN CREATE ROLE birja_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; END IF; END$$;",
            "birja_ops_test",
        )
        require(
            sql(
                dc,
                "SELECT NOT (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) FROM pg_roles WHERE rolname='birja_migrator';",
                "birja_ops_test",
            ).strip()
            == b"t"
        )
        sql(
            dc,
            f"CREATE DATABASE {CLONE} OWNER birja_migrator TEMPLATE template0;",
            "birja_ops_test",
        )
        created = True
        # A fresh clone has no application access while ACLs are intentionally
        # omitted by pg_restore and its0012 authority is independently checked.
        sql(dc, f"REVOKE CONNECT ON DATABASE {CLONE} FROM PUBLIC;", "birja_ops_test")
        call(
            dc
            + [
                "exec",
                "-T",
                "postgres",
                "pg_restore",
                "-U",
                "birja_migrator",
                "-d",
                CLONE,
                "--no-owner",
                "--no-acl",
                "--role=birja_migrator",
                "--exit-on-error",
                "--single-transaction",
            ],
            dump,
        )
        revision=sql(dc,"SELECT version_num FROM public.alembic_version").strip()
        if revision.decode() in ('0020', *CLOSURE_REVISIONS):
            # Current admission forbids migrator ownership of database/schema.
            # Keep relation/routine ownership with the restricted migrator;
            # administrative container identity owns only these boundaries.
            sql(dc, f'ALTER DATABASE {CLONE} OWNER TO {BOOT}; GRANT CONNECT ON DATABASE {CLONE} TO birja_migrator;', 'birja_ops_test')
            call(dc + ['exec','-T','postgres','psql','-XqAt','-v','ON_ERROR_STOP=1',
                       '-U',BOOT,'-d',CLONE],
                 b'ALTER SCHEMA public OWNER TO pg_database_owner; REVOKE CREATE ON SCHEMA public FROM PUBLIC; GRANT USAGE,CREATE ON SCHEMA public TO birja_migrator;')
            # Fixed roles are created outside the clone, with no runtime login.
            sql(dc, """DO $$ DECLARE n text; BEGIN
              FOREACH n IN ARRAY ARRAY['birja_app','birja_scheduler','birja_action_operator'] LOOP
                IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=n) THEN
                  EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',n);
                END IF;
              END LOOP; END $$;""", 'birja_ops_test')
            if revision.decode() in CLOSURE_REVISIONS:
                require(manifest is not None)
                restore_closure_authority(dc, manifest)
            else:
                restore_management_authority(dc)
        if revision == b'0017':
            restore_portfolio_authority(dc)
        elif revision == b'0014':
            restore_dividend_authority(dc)
        if revision in (b'0012',b'0013',b'0014'):
            if revision in (b'0013',b'0014'):
                restore_execution_authority(dc, revision.decode())
            restore_resolution_authority(dc, revision.decode())
        yield
    finally:
        if created:
            sql(dc, f"DROP DATABASE {CLONE} WITH (FORCE);", "birja_ops_test")


def restore(args):
    # No operational env override is accepted, including ambient Compose options.
    require(
        not any(
            k in os.environ
            for k in [
                "COMPOSE_FILE",
                "COMPOSE_PROJECT_NAME",
                "DOCKER_HOST",
                "DATABASE_URL",
                "PGUSER",
                "PGDATABASE",
                "PGHOST",
                "APP_DIR",
            ]
        )
    )
    parser = argparse.ArgumentParser(allow_abbrev=False)
    require(
        len([x.split("=", 1)[0] for x in args if x.startswith("--")])
        == len({x.split("=", 1)[0] for x in args if x.startswith("--")})
    )
    parser.add_argument("--isolated-clone", action="store_true")
    parser.add_argument("--synthetic")
    parser.add_argument("--approved-clone", action="store_true")
    parser.add_argument("--snapshot", required=True)
    a = parser.parse_args(args)
    require(re.fullmatch(r"[0-9a-f]{64}", a.snapshot))
    require(bool(a.synthetic) != a.approved_clone)
    b = backup_module()
    c = b.load_config(["--synthetic", a.synthetic] if a.synthetic else [])
    if a.synthetic:
        require(c["db_user"] == BOOT and c["db_name"] == "birja_source_test")
    require(not a.isolated_clone or a.synthetic)
    dc = compose(
        "birja-ops-test"
        if a.synthetic and not a.isolated_clone
        else "birja-restore-check",
        **({"successor": True} if installed_successor(synthetic=bool(a.synthetic)) else {}),
    )
    job = b.Job(c)
    job.state.mkdir(mode=0o700, parents=True, exist_ok=True)
    b.private_dir(job.state)
    with job.lock() as lock:
        owns_server = False
        started = int(time.time())
        attempt = {
            "format": 1,
            "run_id": os.urandom(16).hex(),
            "snapshot_id": a.snapshot,
            "ok": False,
            "started_epoch": started,
            "started_utc": b.utc(started),
        }
        b.atomic(job.state / "restore-last-attempt.json", attempt)
        previous_signals = {}

        def interrupted(signum, frame):
            raise InterruptedError("restore interrupted")

        for signum in [signal.SIGTERM, signal.SIGINT]:
            previous_signals[signum] = signal.signal(signum, interrupted)
        try:
            binding = b.recovery_binding(c)
            job.refresh_quota(lock)
            if a.approved_clone or a.isolated_clone:
                require(not call(dc + ["ps", "-q"]).strip())
                owns_server = True
                start_recovery(dc)
            check_running(dc)
            snapshots = json.loads(job.restic("snapshots", a.snapshot))
            require(job.check_scope(snapshots) == [a.snapshot])
            with tempfile.TemporaryDirectory(prefix="restore-", dir=job.state) as tmp:
                target = Path(tmp)
                job.restic("restore", a.snapshot, "--target", str(target), "--verify")
                require(
                    {p.name for p in target.iterdir()}
                    == {"database.dump", "manifest.json", "recovery.tar"}
                )
                for p in target.iterdir():
                    require(
                        p.is_file()
                        and not p.is_symlink()
                        and p.stat().st_size <= c["max_stage_bytes"]
                    )
                manifest = json.loads((target / "manifest.json").read_text())
                recovery_contract(manifest['revision']).validate_manifest(manifest)
                require(digest(target / "database.dump") == manifest["archive_sha256"])
                if manifest['revision'] in METAL_REVISIONS:
                    require(manifest["release"] == c["release"])
                    require(manifest["source_binding"] == binding)
                    require(manifest["recovery_sha256"] == digest(target / "recovery.tar"))
                with restored(dc, (target / "database.dump").read_bytes(), manifest=manifest):
                    verify(dc, manifest, quarantined=manifest['revision'] not in CLOSURE_REVISIONS)
                attempt.update(
                    binding,
                    source_release=manifest["release"],
                    source_revision=manifest["revision"],
                    manifest_sha256=digest(target / "manifest.json"),
                    dump_sha256=digest(target / "database.dump"),
                    recovery_sha256=digest(target / "recovery.tar"),
                )
                if "source_binding" in manifest:
                    require(
                        manifest["source_binding"] == binding
                        and manifest["recovery_sha256"] == attempt["recovery_sha256"]
                    )
            if owns_server:
                call(dc + ["down", "-v", "--remove-orphans"], timeout=60)
                require(not call(dc + ["ps", "-q"]).strip())
                owns_server = False
            require(binding == b.recovery_binding(c))
            completed = int(time.time())
            attempt.update(
                ok=True, completed_epoch=completed, completed_utc=b.utc(completed)
            )
            b.atomic(job.state / "restore-last-success.json", attempt)
            b.atomic(job.state / "restore-last-attempt.json", attempt)
        except BaseException:
            completed = int(time.time())
            attempt.update(
                ok=False, completed_epoch=completed, completed_utc=b.utc(completed)
            )
            b.atomic(job.state / "restore-last-attempt.json", attempt)
            raise
        finally:
            try:
                if owns_server:
                    call(dc + ["down", "-v", "--remove-orphans"], timeout=60)
            finally:
                for signum, handler in previous_signals.items():
                    signal.signal(signum, handler)


def main():
    os.umask(0o077)
    try:
        require(len(sys.argv) > 1)
        if sys.argv[1] == "restore":
            restore(sys.argv[2:])
        elif sys.argv[1] == "bundle":
            bundle(sys.argv[2:])
        else:
            raise ValueError("mode")
        return 0
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        print("recovery=false step=guard-or-verification", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
