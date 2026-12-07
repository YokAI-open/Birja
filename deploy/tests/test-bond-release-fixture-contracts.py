#!/usr/bin/env python3
"""Offline contract checks for the isolated bond release witness."""

import importlib.util
import sys
import unittest
from copy import deepcopy
from pathlib import Path


path = Path(__file__).with_name("bond-release-fixture.py")
spec = importlib.util.spec_from_file_location("bond_release_fixture", path)
fixture = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fixture
spec.loader.exec_module(fixture)

RUN = "1" * 32
NETWORK = "2" * 64
POSTGRES = "3" * 64
REDIS = "4" * 64
APP_IMAGE = "sha256:" + "5" * 64
PG_IMAGE = "sha256:" + "6" * 64
REDIS_IMAGE = "sha256:" + "7" * 64
SOURCE = "8" * 40
SCHEDULER = "9" * 64
LABELS = {"org.birja.fixture": "bond-release", "org.birja.fixture.id": RUN}


def image():
    return {
        "Id": APP_IMAGE,
        "Config": {"Labels": {"org.opencontainers.image.revision": SOURCE}},
        "RootFS": {"Layers": ["sha256:" + "8" * 64]},
    }


def sample_binding():
    runner = image()
    return {
        "version": 1,
        "fixture_id": RUN,
        "network": NETWORK,
        "postgres": POSTGRES,
        "redis": REDIS,
        "postgres_image": PG_IMAGE,
        "redis_image": REDIS_IMAGE,
        "image": {
            "id": APP_IMAGE,
            "source_commit": SOURCE,
            "app_tree": "0" * 40,
            "context_sha256": "1" * 64,
            "config_sha256": fixture.fingerprint(runner["Config"]),
            "rootfs_sha256": fixture.fingerprint(runner["RootFS"]),
        },
    }


def service(container, image_id, name):
    return {
        "Id": container,
        "Image": image_id,
        "State": {"Running": True},
        "Config": {"Labels": LABELS.copy()},
        "HostConfig": {"Privileged": False, "PidMode": "", "PortBindings": {}},
        "NetworkSettings": {
            "Networks": {"fixture": {"NetworkID": NETWORK, "Aliases": [name]}}
        },
    }


class FixtureBindingTests(unittest.TestCase):
    def setUp(self):
        self.binding = sample_binding()
        self.network = {
            "Id": NETWORK,
            "Driver": "bridge",
            "Internal": True,
            "Labels": LABELS.copy(),
            "Containers": {POSTGRES: {}, REDIS: {}},
        }
        self.postgres = service(POSTGRES, PG_IMAGE, "postgres")
        self.redis = service(REDIS, REDIS_IMAGE, "redis")

    def test_exact_owned_runtime_is_accepted(self):
        fixture.validate_binding(self.binding)
        fixture.validate_topology(self.binding, self.network, self.postgres, self.redis)
        fixture.validate_image(self.binding["image"], image())

    def test_extra_binding_options_and_ambiguous_pairs_are_refused(self):
        for update in ({"database": "other"}, {"redis": POSTGRES}, {"version": True}):
            with self.subTest(update=update), self.assertRaises(fixture.WitnessError):
                fixture.validate_binding(self.binding | update)

    def test_fixture_refuses_wrong_network_wrong_alias_or_foreign_container(self):
        for wrong in (
            self.network | {"Internal": False},
            self.network | {"Containers": {POSTGRES: {}, REDIS: {}, SCHEDULER: {}}},
            self.network | {"Labels": {"org.birja.fixture": "other"}},
        ):
            with self.subTest(network=wrong), self.assertRaises(fixture.WitnessError):
                fixture.validate_topology(self.binding, wrong, self.postgres, self.redis)
        wrong_alias = service(POSTGRES, PG_IMAGE, "wrong")
        with self.assertRaises(fixture.WitnessError):
            fixture.validate_topology(self.binding, self.network, wrong_alias, self.redis)

    def test_current_scheduler_identity_is_bound_to_the_same_runtime(self):
        network = self.network | {"Containers": {POSTGRES: {}, REDIS: {}, SCHEDULER: {}}}
        scheduler = service(SCHEDULER, APP_IMAGE, "scheduler")
        fixture.validate_topology(self.binding, network, self.postgres, self.redis, scheduler)
        with self.assertRaises(fixture.WitnessError):
            fixture.validate_topology(
                self.binding, network, self.postgres, self.redis, scheduler | {"Image": PG_IMAGE}
            )

    def test_same_image_tag_is_not_sufficient(self):
        altered = deepcopy(image())
        altered["RootFS"]["Layers"] += ["sha256:" + "9" * 64]
        with self.assertRaises(fixture.WitnessError):
            fixture.validate_image(self.binding["image"], altered)

    def test_replay_can_only_select_the_named_clone(self):
        self.assertEqual(fixture.database_for("prepare"), "birja_test")
        self.assertEqual(fixture.database_for("replay"), "birja_restore_test")
        self.assertNotEqual(fixture.database_marker(RUN, fixture.database_for("replay")),
                            fixture.database_marker(RUN, fixture.database_for("prepare")))
        with self.assertRaises(fixture.WitnessError):
            fixture.database_for("deployment")

    def test_receipt_must_be_from_the_expected_stage_source_and_fixture(self):
        receipt = {"operation": "prepare", "source_commit": SOURCE, "fixture_id": RUN,
                   "image": self.binding["image"]}
        fixture.validate_previous(receipt, self.binding, "settled")
        for update in ({"operation": "settled"}, {"source_commit": "a" * 40},
                       {"fixture_id": "0" * 32}, {"image": self.binding["image"] | {"id": PG_IMAGE}}):
            with self.subTest(update=update), self.assertRaises(fixture.WitnessError):
                fixture.validate_previous(receipt | update, self.binding, "settled")

    def test_settlement_marker_requires_completed_ordinary_cycle(self):
        ready = {"status": "ready", "mode": "serving", "reason": "cycle_completed",
                 "revision": "0031", "daily_capture_enabled": True, "queue": "empty",
                 "cycle": {"status": "ok", "retried": 0},
                 "cycle_completed_at": "2026-12-07 17:00:00+00:00"}
        fixture.validate_marker(ready)
        for update in ({"mode": "prestart"}, {"queue": "due"}, {"revision": "0030"},
                       {"daily_capture_enabled": False}, {"cycle": {"status": "source_error"}}):
            with self.subTest(update=update), self.assertRaises(fixture.WitnessError):
                fixture.validate_marker(ready | update)


if __name__ == "__main__":
    unittest.main()
