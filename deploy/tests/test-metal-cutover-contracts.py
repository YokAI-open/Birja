#!/usr/bin/env python3
"""Exercise the metals controller on local, owned fixtures."""

import copy
from decimal import Decimal
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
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

    def test_candidate_config_uses_a_separate_network_and_pinned_volume_pair(self):
        stage = load_stage()
        spec = importlib.util.spec_from_file_location("metal_compose", ROOT / "deploy/tests/test-metal-compose.py")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        env = {key: os.environ[key] for key in ("PATH", "HOME")}
        env.update(fixture.FIXTURE | {
            "BIRJA_APP_DIR": str(ROOT), "BIRJA_OPS_DIR": str(ROOT),
            "BIRJA_MIGRATOR_CONTEXT": str(ROOT / "backend"), "METAL_COLLECTION_ENABLED": "true",
        })
        with tempfile.TemporaryDirectory(prefix="birja-metal-projection-") as temp:
            volume = Path(temp) / "volumes.json"
            networks = Path(temp) / "networks.yml"
            volumes = stage.ops.binding_overlay({"volumes": request()["volumes"]})
            volume.write_text(json.dumps({"volumes": volumes}))
            networks.write_bytes(stage.CANDIDATE_NETWORKS)
            raw = subprocess.check_output([
                "docker", "compose", "--project-name", stage.PROJECT, "--env-file", "/dev/null",
                "-f", str(ROOT / "docker-compose.prod.yml"), "-f", str(ROOT / "deploy/db-security.compose.yml"),
                "-f", volume, "-f", networks, "--profile", "migrate", "config", "--format", "json",
            ], cwd=ROOT, env=env, timeout=20)
        config = json.loads(raw)
        self.assertEqual(config["name"], stage.PROJECT)
        self.assertEqual(config["volumes"], volumes)
        self.assertFalse(config["services"]["backend"].get("ports"))
        self.assertEqual(config["services"]["scheduler"]["environment"]["METAL_COLLECTION_ENABLED"], "true")
        self.assertTrue(config["networks"]["data"]["internal"])
        self.assertFalse(config["networks"]["app"].get("ipam"))
        for name, network in config["networks"].items():
            self.assertEqual(network["name"], f"{stage.PROJECT}_{name}")


def stage_report(at=NOW):
    deadline = datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)
    return {
        "checked_at": at.isoformat(), "ready": True, "schema_revision": "0033",
        "collection_enabled": True, "trade_valid_until": deadline.isoformat(),
        "review": {"source": "worldspotrate", "digest": "0" * 64, "revision": 1,
                   "valid_until": "2026-12-10T00:00:00Z"},
        "collection": {"can_advance": True, "current_slot": 1, "next_slot": 1,
                       "next_slot_at": at.isoformat(), "slots": []},
        "markets": [
            {"symbol": symbol, "eligible": True, "trade_valid_until": deadline.isoformat(),
             "observation_review_revision": 1,
             "mark": {"quote_id": str(index), "price_date": "2026-12-07", "price": price}}
            for index, (symbol, price) in enumerate((("XAU", "4000.00"), ("XAG", "45.00"), ("XPT", "1500.00")), 1)
        ],
    }


class AdmissionContracts(unittest.TestCase):
    def test_candidate_rejects_stale_incomplete_or_different_review(self):
        stage = load_stage()
        report = stage_report()
        self.assertEqual(len(stage.admission(report, request(), NOW)["quotes"]), 3)
        for invalid, at in (
            (report, NOW + timedelta(minutes=5)),
            (report | {"markets": report["markets"][:-1]}, NOW),
            (report | {"review": report["review"] | {"digest": "1" * 64}}, NOW),
            (report | {"trade_valid_until": NOW.isoformat()}, NOW),
        ):
            with self.assertRaises(ValueError):
                stage.admission(invalid, request(), at)

    def test_discarded_success_and_unknown_attempt_do_not_restore_budget(self):
        stage = load_stage()
        ledger = {}
        stage.reserve_day(ledger, "2026-12-08", 1, "a" * 64)
        with self.assertRaises(ValueError):
            stage.reserve_day(ledger, "2026-12-08", 2, "b" * 64)
        stage.resolve_day(ledger, "2026-12-08", 1, "a" * 64, "complete")
        for slot in (1, 2):
            with self.assertRaises(ValueError):
                stage.reserve_day(ledger, "2026-12-08", slot, "b" * 64)
        stage.reserve_day(ledger, "2026-12-09", 1, "b" * 64)
        stage.resolve_day(ledger, "2026-12-09", 1, "b" * 64, "failed")
        with self.assertRaises(ValueError):
            stage.reserve_day(ledger, "2026-12-09", 1, "c" * 64)
        stage.reserve_day(ledger, "2026-12-09", 2, "c" * 64)

    def test_slot_must_match_the_actual_clock_checked_again_before_dispatch(self):
        stage = load_stage()
        report = stage_report(NOW.replace(hour=3, minute=54, second=59))
        self.assertEqual(stage.claim_slot(report, NOW.replace(hour=3, minute=54, second=59)), ("2026-12-08", 1))
        with self.assertRaises(ValueError):
            stage.claim_slot(report, NOW.replace(hour=3, minute=55))


def sample_fills():
    cash = Decimal("10000.00")
    legs = []
    for symbol, name, price in (("XAU", "Gold", "4000.00"), ("XAG", "Silver", "45.00"),
                                ("XPT", "Platinum", "1500.00")):
        mark = {"quote_id": str(len(legs) + 1), "price": price, "price_date": "2026-12-07",
                "observed_at": "2026-12-07T00:00:00Z", "published_at": "2026-12-08T00:20:00Z",
                "source": "worldspotrate", "mode": "daily_reference", "basis": "utc_daily_composite_close"}
        for side in ("buy", "sell"):
            delta = (Decimal(price) * Decimal("0.001")).quantize(Decimal("0.01"))
            if side == "buy":
                delta = -delta
            trade_id = len(legs) + 1
            receipt = {
                "trade_id": str(trade_id), "portfolio_id": "12", "idempotency_key": f"00000000-0000-4000-8000-{trade_id:012d}",
                "symbol": symbol, "name": name, "side": side, "quantity": "0.001", "cash_before": str(cash),
                "cash_delta": str(delta), "cash_after": str(cash + delta),
                "quantity_before": "0.000" if side == "buy" else "0.001",
                "quantity_after": "0.001" if side == "buy" else "0.000",
                "executed_at": f"2026-12-08T00:30:{trade_id:02d}Z", "mark": mark,
            }
            history = {"id": f"metal_trade:{trade_id}", "kind": "metal_trade", "asset_type": "metal", "symbol": symbol,
                       "name": name, "side": side, "quantity": receipt["quantity"], "cash_delta": str(delta),
                       "filled_at": receipt["executed_at"], "recorded_at": receipt["executed_at"], "mark": mark}
            legs.append({"receipt": receipt, "replay": copy.deepcopy(receipt), "history": history})
            cash += delta
    state = {"cash": "10000.00", "quantities": dict.fromkeys(("XAU", "XAG", "XPT"), "0.000")}
    return {"portfolio_id": "12", "user_id": "1", "fills": legs,
            "before": state | {"trade_count": 0}, "after": state | {"trade_count": 6}}


class ServingContracts(unittest.TestCase):
    def test_six_unique_reconciled_confirmations_and_normal_history(self):
        stage = load_stage()
        value = sample_fills()
        self.assertEqual(len(stage.validate_fills(value)), 6)
        for change in ("partial", "wrong-original", "wrong-history", "duplicate", "wrong-cash"):
            sample = copy.deepcopy(value)
            if change == "partial":
                sample["fills"].pop()
            elif change == "wrong-original":
                sample["fills"][0]["replay"]["trade_id"] = "12"
            elif change == "wrong-history":
                sample["fills"][0]["history"]["quantity"] = "0.009"
            elif change == "duplicate":
                sample["fills"][5] = sample["fills"][0]
            else:
                sample["after"]["cash"] = "10001.00"
            with self.subTest(change=change), self.assertRaises(ValueError):
                stage.validate_fills(sample)


if __name__ == "__main__":
    unittest.main()
