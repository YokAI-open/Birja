#!/usr/bin/env python3
"""Run the exact metals recovery lanes on isolated PostgreSQL and Redis."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, ROOT / "deploy/tests" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def current_image(campaign, source):
    sources = campaign.source
    commit = source["commit"]
    app_tree = source["app_tree"]
    assert sources.git("rev-parse", commit + ":backend/app").decode().strip() == app_tree
    payload = sources.git("archive", commit, "backend")
    directory = campaign.root / "current-source"
    directory.mkdir(mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        archive.extractall(directory, filter="data")
    sources.verify_source_tree(directory, payload)
    context = hashlib.sha256(payload).hexdigest()
    tag = campaign.smoke.campaign_image_tag(
        "birja-portfolio-current:" + commit[:12] + "-" + context[:20], campaign.archive,
    )
    campaign.docker(
        "build", "--target", "runtime", "--label", f"org.opencontainers.image.revision={commit}",
        "-t", tag, directory / "backend", timeout=600,
    )
    sources.verify_source_tree(directory, payload)
    identity = sources.image_binding(
        json.loads(campaign.docker("image", "inspect", tag)), source_commit=commit,
        app_tree=app_tree, context_sha256=context,
    )
    sources.verify_image(identity, json.loads(campaign.docker("image", "inspect", identity["id"])))
    sources.record_image_binding(campaign.archive, "current" + campaign.target, identity)
    return directory, identity


@contextmanager
def staged_campaign(archive, archive_sha, *, target="0033"):
    """Keep the exact staged toolkit and its owned fixture alive between stages."""
    ops = load("ops-fixtures")
    recovery = ops.r
    witness = load("metal-recovery-fixture")
    archive = Path(archive).absolute()
    assert archive == archive.resolve(strict=True), "use the exact local recovery archive path"
    profile = "deploy-recovery-v13" if target == "0034" else "deploy-recovery-v12"
    inventory = recovery.bundle_verify(archive, archive_sha, required_profile=profile)
    source = recovery.require_metal_source_binding(inventory)
    with tempfile.TemporaryDirectory(prefix="birja-backup-test-metal-recovery-") as temporary:
        root = Path(temporary)
        campaign = witness.campaign(ops, root, archive, archive_sha, target=target)
        try:
            campaign.stage(source, current_image)
            yield campaign, source
        finally:
            campaign.close()
            assert recovery.digest(archive) == archive_sha


def execute(archive, archive_sha, *, upgrades, cold_restore, expected_snapshot=None):
    """Use one authenticated toolkit for both independent owned lanes."""
    with staged_campaign(archive, archive_sha) as (campaign, source):
        evidence = campaign.run(upgrades=upgrades, cold_restore=cold_restore,
                                expected_snapshot=expected_snapshot)
    return {"archive_sha256": archive_sha, "source": source, **evidence}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upgrades", action="store_true")
    parser.add_argument("--cold-restore", action="store_true")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--expected-snapshot")
    args = parser.parse_args(argv)
    if not (args.upgrades or args.cold_restore):
        parser.error("select at least one recovery lane")
    if bool(args.archive) != bool(args.archive_sha256):
        parser.error("supply the archive and its authenticated SHA-256 together")
    if args.expected_snapshot and not args.cold_restore:
        parser.error("snapshot matching requires the encrypted restore lane")
    with tempfile.TemporaryDirectory(prefix="birja-backup-test-metal-package-") as temporary:
        archive = args.archive or (Path(temporary) / "recovery.tar.gz")
        sha = args.archive_sha256
        if args.archive is None:
            subprocess.run(["bash", "deploy/recovery-bundle.sh", "package-v12", str(archive)],
                           cwd=ROOT, check=True, timeout=360,
                           env={"PATH": os.defpath + ":/usr/local/bin", "LANG": "C.UTF-8"})
            with archive.open("rb") as stream:
                sha = hashlib.file_digest(stream, "sha256").hexdigest()
        result = execute(archive, sha, upgrades=args.upgrades, cold_restore=args.cold_restore,
                         expected_snapshot=args.expected_snapshot)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
