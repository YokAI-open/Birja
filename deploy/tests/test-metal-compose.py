#!/usr/bin/env python3
"""Verify the effective production scheduler configuration with synthetic inputs."""

import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLAG = "METAL_COLLECTION_ENABLED"
COMMAND = [
    "docker",
    "compose",
    "--env-file",
    "/dev/null",
    "-f",
    "docker-compose.prod.yml",
    "config",
    "--format",
    "json",
]
FIXTURE = {
    "POSTGRES_USER": "birja_test",
    "POSTGRES_PASSWORD": "disposable-check",
    "POSTGRES_DB": "birja_test",
    "REDIS_PASSWORD": "disposable-check",
    "APP_DATABASE_URL": "postgresql+asyncpg://birja_app:test@postgres/birja_test",
    "SCHEDULER_DATABASE_URL": "postgresql+asyncpg://birja_scheduler:test@postgres/birja_test",
    "MIGRATOR_DATABASE_URL": "postgresql+asyncpg://birja_migrator:test@postgres/birja_test",
    "OTP_HMAC_SECRET": "disposable-check",
    "JWT_SECRET": "disposable-check",
    "RESEND_API_KEY": "disposable-check",
    "EMAIL_FROM": "test@example.invalid",
}


class ProductionMetalConfiguration(unittest.TestCase):
    def test_collection_flag_defaults_off_and_only_configures_the_scheduler(self):
        baseline = {key: os.environ[key] for key in ("PATH", "HOME") if key in os.environ}
        baseline.update(FIXTURE)
        for value in (None, "true", "false"):
            with self.subTest(value=value):
                environment = baseline if value is None else {**baseline, FLAG: value}
                services = json.loads(
                    subprocess.check_output(COMMAND, cwd=ROOT, env=environment, timeout=20)
                )["services"]
                owner = [
                    name
                    for name, service in services.items()
                    if FLAG in service.get("environment", {})
                ]
                self.assertEqual(owner, ["scheduler"])
                self.assertEqual(services["scheduler"]["environment"][FLAG], value or "false")
                self.assertEqual(
                    services["scheduler"]["environment"]["DATABASE_URL"],
                    FIXTURE["SCHEDULER_DATABASE_URL"],
                )


if __name__ == "__main__":
    unittest.main()
