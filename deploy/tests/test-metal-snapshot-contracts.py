#!/usr/bin/env python3
"""Verify exact source and snapshot boundaries for the metals release."""

import runpy
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKUP = runpy.run_path(str(ROOT / "deploy/backup-snapshot.py"))
TOOLS = runpy.run_path(str(ROOT / "deploy/verify-restore.py"))
SOURCES = runpy.run_path(str(ROOT / "deploy/tests/portfolio-sources.py"))


class MetalProfileContract(unittest.TestCase):
    def test_v12_keeps_prior_and_transitional_sources_separate(self):
        legacy = TOOLS["retained_closure_sources"](10)
        current = TOOLS["retained_closure_sources"](11)
        self.assertEqual(set(current) - set(legacy), {
            "sources/portfolio0031.tar", "sources/portfolio0032.tar",
        })
        self.assertEqual({name: current[name] for name in legacy}, legacy)
        for revision in ("0031", "0032"):
            lane = "portfolio" + revision
            data = SOURCES["source_archive"](lane)
            self.assertTrue(data)
        self.assertEqual(SOURCES["profile_for"]("0033")["profile"], "deploy-recovery-v12")
        with self.assertRaises(ValueError):
            SOURCES["profile_for"]("0032")

    def test_v12_profile_requires_current_schema_and_complete_payload(self):
        inventory = {
            "recovery_profile": "deploy-recovery-v12",
            "portfolio_payload": {"version": 11, "revision": "0033"},
            "postgres_profile": TOOLS["SUCCESSOR_POSTGRES_PROFILE"],
        }
        self.assertTrue(TOOLS["successor_postgres"](inventory))
        self.assertIn("deploy/metal-release-stage.py", TOOLS["portfolio_payload_files"](inventory))
        for revision in ("0031", "0032"):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                TOOLS["successor_postgres"]({
                    **inventory, "portfolio_payload": {"version": 11, "revision": revision},
                })

    def test_v12_source_binding_refuses_a_different_tested_commit(self):
        source = {"commit": "a" * 40, "app_tree": "b" * 40,
                  "alembic_tree": "c" * 40, "compose_sha256": "d" * 64}
        self.assertEqual(
            TOOLS["require_metal_source_binding"]({"source_binding": source, "tested_source": source["commit"]}),
            source,
        )
        with self.assertRaises(ValueError):
            TOOLS["require_metal_source_binding"]({"source_binding": source, "tested_source": "0" * 40})


class MetalSnapshotContract(unittest.TestCase):
    def test_collection_and_typed_daily_rows_have_total_order(self):
        manifest = BACKUP["manifest_sql"]("0033")
        for table in (
            "metal_source_reviews", "metal_observations", "metal_collection_slots",
            "metal_fill_facts", "portfolio_daily_metal_values",
        ):
            self.assertIn(f"('{table}')", manifest)
            self.assertIn(f"FROM {table}", manifest)
            self.assertIn(table, BACKUP["contract_columns"]("0033"))
            self.assertNotIn(table, BACKUP["contract_columns"]("0031"))
        self.assertIn('ORDER BY row_key,body COLLATE "C"', manifest)
        self.assertIn("valuation_review_revision::text", manifest)
        self.assertIn("to_char(reserved_at,", manifest)
        self.assertIn("to_char(price_date,", manifest)
        self.assertEqual(
            set(BACKUP["identity_tables"]("0033")) - set(BACKUP["identity_tables"]("0031")),
            {"metal_observations"},
        )
        with self.assertRaises(ValueError):
            BACKUP["manifest_sql"]("0032")

    def test_clone_projection_requires_metal_integrity_and_exact_evidence(self):
        expected = dict.fromkeys((
            "tables", "identity_state", "financial", "schema", "portfolio_state",
            "management_state", "closure_state", "stock_invalid", "catalog_active_generation",
            "catalog_finance_invalid", "daily_value_state", "dividend_launch_policy", "bond_invalid",
        ))
        expected.update(revision="0033", metal_invalid=0)
        TOOLS["closure_evidence_matches"](expected, expected)
        with self.assertRaises(ValueError):
            TOOLS["closure_evidence_matches"]({**expected, "metal_invalid": 1}, expected)


if __name__ == "__main__":
    unittest.main()
