#!/usr/bin/env python3
"""Verify the finite bond snapshot inventory with synthetic evidence."""

import importlib.util
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DDL = tuple(ROOT.glob("backend/alembic/sql/003[01]_bond_*.sql"))
RETAINED_0029 = "c558d7d4deb2e13d005013033c6ae74d3ddffe4e"
INITIAL_0031 = "13282395af9888544911f512c0e032499e08accc"
REPLAY_FIX_0031 = "7eefbaf8da231fef8478db6d04d38fa590ef4cc2"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


backup = load_module("backup_snapshot", ROOT / "deploy/backup-snapshot.py")


def bond_ddl():
    """Derive the expected tables, columns and identities from actual DDL."""
    inventory = {}
    identities = set()
    for path in DDL:
        for table, body in re.findall(
            r"CREATE TABLE public\.(bond_\w+) \(\n(.+?)\n\);",
            path.read_text(),
            re.S,
        ):
            declarations = re.findall(r"^    (\w+) ([A-Z]+).*?$", body, re.M)
            inventory[table] = {column for column, _ in declarations if column != "CONSTRAINT"}
            if re.search(r"^    id BIGINT GENERATED ALWAYS AS IDENTITY", body, re.M):
                identities.add(table)
    return inventory, identities


def dump_sequence_rows(tables):
    return "".join(
        f"SELECT pg_catalog.setval('public.{table}_id_seq', {index}, true);\n"
        for index, table in enumerate(tables, start=1)
    ).encode()


def copy_source(root, commit, names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.check_output(
            ["git", "show", f"{commit}:{name}"], cwd=ROOT, timeout=10,
        ))


class BondSnapshotContract(unittest.TestCase):
    def setUp(self):
        source = self.enterContext(tempfile.TemporaryDirectory())
        self.bond_root = Path(source)
        copy_source(self.bond_root, INITIAL_0031, backup.BOND_INITIAL_SOURCE_SHA256)

    def test_exact_sources_keep_the_0029_manifest_projection(self):
        backup.require_closure_source(self.bond_root, revision="0031", allow_successor=False)
        with self.assertRaises(ValueError):
            backup.require_closure_source(self.bond_root, revision="0029", allow_successor=False)
        with tempfile.TemporaryDirectory() as directory:
            retained = Path(directory)
            for name in (
                *backup.DIVIDEND_LAUNCH_SOURCE_SHA256,
                "deploy/backup-snapshot.py",
                "deploy/backup-manifest.sql",
            ):
                path = retained / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(
                    ["git", "show", f"{RETAINED_0029}:{name}"], cwd=ROOT, timeout=10,
                ))
            previous = load_module("retained_snapshot", retained / "deploy/backup-snapshot.py")
            backup.require_closure_source(retained, revision="0029", allow_successor=False)
            with self.assertRaises(ValueError):
                backup.require_closure_source(retained, revision="0031", allow_successor=False)
            self.assertEqual(backup.manifest_sql("0029"), previous.manifest_sql("0029"))
            self.assertEqual(backup.schema_guard_sql("0029"), previous.schema_guard_sql("0029"))

    def test_exact_initial_and_replay_fix_sources_can_recover_0031(self):
        backup.require_closure_source(self.bond_root, revision="0031", allow_successor=False)
        with tempfile.TemporaryDirectory() as directory:
            retained = Path(directory)
            copy_source(retained, REPLAY_FIX_0031, backup.BOND_SOURCE_SHA256)
            backup.require_closure_source(retained, revision="0031", allow_successor=False)
            source = retained / "backend/app/services/corporate_actions.py"
            source.write_bytes(source.read_bytes() + b"\n# Unexpected change\n")
            with self.assertRaises(ValueError):
                backup.require_closure_source(retained, revision="0031", allow_successor=False)

    def test_exact_tables_columns_and_identity_scope(self):
        bond_columns, bond_identities = bond_ddl()
        self.assertEqual(len(bond_columns), 7)
        self.assertEqual(len(bond_identities), 5)
        self.assertEqual(
            backup.contract_columns("0031"),
            {**backup.contract_columns("0029"), **bond_columns},
        )
        self.assertEqual(
            set(backup.identity_tables("0031")),
            set(backup.identity_tables("0029")) | bond_identities,
        )
        for revision in ("0030", "0032"):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                backup.contract_columns(revision)

    def test_sequence_state_rejects_missing_or_foreign_identity(self):
        tables = backup.identity_tables("0031")
        # PostgreSQL records a never-used sequence with is_called=false.
        rows = dump_sequence_rows(tables).replace(b", 1, true);", b", 1, false);")
        states = backup.dump_identity_state(rows, "0031")
        self.assertEqual(states[0], [tables[0], 1, False])
        self.assertEqual(states[1:], [[table, index, True] for index, table in enumerate(tables[1:], 2)])
        with self.assertRaises(ValueError):
            backup.dump_identity_state(dump_sequence_rows(tables[:-1]), "0031")
        with self.assertRaises(ValueError):
            backup.dump_identity_state(dump_sequence_rows([*tables, "unowned_fixture"]), "0031")

    def test_projection_adds_bond_rows_and_reuses_bound_launch_policy(self):
        for name in ("backup-snapshot.py", "backup-manifest.sql"):
            (self.bond_root / "deploy" / name).write_bytes((ROOT / "deploy" / name).read_bytes())
        current = load_module("current_snapshot", self.bond_root / "deploy/backup-snapshot.py")
        legacy = current.manifest_sql("0029")
        successor = current.manifest_sql("0031")
        for table in bond_ddl()[0]:
            with self.subTest(table=table):
                self.assertNotIn(f"FROM {table}", legacy)
                self.assertIn(f"FROM {table}", successor)
                self.assertIn(f"('{table}')", successor)
        self.assertIn("SELECT 'bond_fill_facts',trade_id,", successor)
        self.assertIn("SELECT 'bond_contract_heads',issue_id,", successor)
        self.assertIn("('stock_dividend_launch_policy')", successor)
        self.assertIn("'dividend_launch_policy'", successor)
        self.assertIn("recorded_at,'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'", successor)
        self.assertIn("to_char(effective_on,'YYYY-MM-DD')", successor)
        self.assertIn("clean_per_100::text", successor)
        self.assertIn("schedule_fingerprint::text", successor)


if __name__ == "__main__":
    unittest.main()
