#!/usr/bin/env python3
"""Exercise the metals controller on local, owned fixtures."""

import copy
import importlib.util
import socket
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_stage():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("metal_stage", ROOT / "deploy/metal-release-stage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NOW = datetime(2026, 12, 8, 0, 30, tzinfo=timezone.utc)
SOURCE = "a" * 40


def request():
    return {
        "format": 1,
        "approved_host": socket.gethostname(),
        "release": SOURCE,
        "hosted_run_id": 345,
        "archive_sha256": "a" * 64,
        "receipt_sha256": "b" * 64,
        "previous_archive_sha256": "c" * 64,
        "previous_ops_sha256": "d" * 64,
        "previous_release": "b" * 40,
        "previous_revision": "0031",
        "previous_collection_enabled": False,
        "prod_env_sha256": "e" * 64,
        "review_sha256": "f" * 64,
        "review_revision": 1,
        "review_digest": "0" * 64,
        "maintenance_start": "2026-12-08T00:15:00Z",
        "maintenance_end": "2026-12-08T03:45:00Z",
        "volumes": {
            name: {
                kind: {"name": f"{name}-{kind}", "created_at": "2026-12-07T10:00:00Z",
                       "driver": "local", "scope": "local"}
                for kind in ("original", "candidate")
            }
            for name in ("pgdata", "redisdata")
        },
    }


class RequestContracts(unittest.TestCase):
    def test_exact_host_source_maintenance_and_independent_volume_pairs(self):
        stage = load_stage()
        approved = request()
        self.assertEqual(stage.validate_request(approved, SOURCE, socket.gethostname()), approved)
        for invalid in (
            approved | {"approved_host": "another-host"},
            approved | {"release": "b" * 40},
            approved | {"previous_revision": "0032"},
            approved | {"clock": "2026-12-08"},
            approved | {"maintenance_end": "2026-12-10T00:00:00Z"},
        ):
            with self.assertRaises(ValueError):
                stage.validate_request(invalid, SOURCE, socket.gethostname())
        duplicate = copy.deepcopy(approved)
        duplicate["volumes"]["pgdata"]["candidate"] = duplicate["volumes"]["pgdata"]["original"]
        with self.assertRaises(ValueError):
            stage.validate_request(duplicate, SOURCE, socket.gethostname())

    def test_route_dispatch_requires_the_explicit_metal_operation(self):
        shell = (ROOT / "deploy/deploy-entrypoint.sh").read_text()
        self.assertIn("['--approved-operation', 'metal-0033-cutover', '--tested-source']", shell)
        self.assertIn("'deploy/metal-release-stage.py'", shell)
        self.assertIn("['--approved-operation', 'bond-0031-cutover', '--tested-source']", shell)
        self.assertIn("['--approved-operation', 'bond-0031-runtime-update', '--tested-source']", shell)
        self.assertIn("'--dividend-status'", shell)


if __name__ == "__main__":
    unittest.main()
