from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import SchedulerSettings, get_scheduler_settings
from tests.test_db_connection import create_test_ca

DB = "postgresql+asyncpg://u:pw@h/db"
REDIS = "redis://:pw@h:6379/0"
APP_SECRETS = ("OTP_HMAC_SECRET", "JWT_SECRET", "RESEND_API_KEY", "EMAIL_FROM", "EMAIL_BACKEND")


def _settings(env: str = "test", **extra: object) -> SchedulerSettings:
    return SchedulerSettings(
        env=env,  # type: ignore[arg-type]
        database_url=DB,
        redis_url=REDIS,
        **extra,  # type: ignore[arg-type]
    )


def test_needs_no_app_secrets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in APP_SECRETS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", DB)
    monkeypatch.setenv("REDIS_URL", REDIS)
    monkeypatch.setenv("PRICE_SOURCE", "kraken")
    monkeypatch.setenv("DATABASE_SSL_CA_FILE", create_test_ca(tmp_path))
    get_scheduler_settings.cache_clear()
    try:
        s = get_scheduler_settings()
    finally:
        get_scheduler_settings.cache_clear()
    assert s.env == "prod"
    assert not hasattr(s, "jwt_secret")
    assert not hasattr(s, "otp_hmac_secret")
    assert not hasattr(s, "resend_api_key")


def test_secrets_in_env_are_ignored_not_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "j" * 40)
    s = _settings()
    assert "jwt_secret" not in s.model_dump()


def test_defaults_match_backend_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRICE_SOURCE", raising=False)
    s = _settings()
    assert s.price_source == "kraken"
    assert s.price_poll_interval_seconds == 60
    assert s.price_max_move == Decimal("0.25")
    assert s.price_confirm_tolerance == Decimal("0.05")
    assert s.price_confirm_polls == 3


def test_dividend_settings_default_to_source_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STOCK_DIVIDEND_LAUNCH_DATE", raising=False)
    monkeypatch.delenv("STOCK_DIVIDEND_POSTING_ENABLED", raising=False)
    settings = _settings()
    assert settings.stock_dividend_launch_date is None
    assert settings.stock_dividend_posting_enabled is False

    monkeypatch.setenv("STOCK_DIVIDEND_LAUNCH_DATE", "")
    assert _settings().stock_dividend_launch_date is None


def test_dividend_launch_date_survives_settings_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOCK_DIVIDEND_LAUNCH_DATE", "2028-02-29")
    monkeypatch.setenv("STOCK_ACTIONS_COVERAGE_START", "2026-01-01T00:00:00Z")
    first = _settings()
    restarted = _settings()

    assert first is not restarted
    expected = date(2028, 2, 29)
    assert first.stock_dividend_launch_date == restarted.stock_dividend_launch_date == expected
    assert first.stock_actions_coverage_start == datetime(2026, 1, 1, tzinfo=UTC)


def test_dividend_launch_accepts_date_from_typed_caller() -> None:
    launch_day = date(2028, 2, 29)
    settings = _settings(stock_dividend_launch_date=launch_day)
    assert settings.stock_dividend_launch_date == launch_day


@pytest.mark.parametrize(
    "value",
    [
        "2027-02-29",
        "2028-2-29",
        "20280229",
        "2028-W09-2",
        "2028-02-29T00:00:00",
        "2028-02-29+00:00",
        "2028-02-29Z",
        " 2028-02-29",
        "2028-02-29\n",
        " ",
        "1835395200",
    ],
)
def test_dividend_launch_refuses_invalid_environment_dates(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("STOCK_DIVIDEND_LAUNCH_DATE", value)
    with pytest.raises(ValidationError, match="stock_dividend_launch_date"):
        _settings()


@pytest.mark.parametrize("value", [datetime(2028, 2, 29), 1835395200, 1835395200.0, True])
def test_dividend_launch_refuses_non_date_typed_values(value: object) -> None:
    with pytest.raises(ValidationError, match="stock_dividend_launch_date"):
        _settings(stock_dividend_launch_date=value)


@pytest.mark.parametrize("env", ["dev", "test"])
def test_dividend_posting_can_be_enabled_in_isolated_settings(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    monkeypatch.setenv("STOCK_DIVIDEND_POSTING_ENABLED", "true")
    settings = _settings(
        env=env,
        stock_actions_enabled=True,
        stock_dividend_launch_date=date(2028, 2, 29),
        stock_actions_coverage_start="2026-01-01T00:00:00Z",
        alpaca_api_key="test-key",
        alpaca_secret_key="test-secret",
    )
    assert settings.stock_dividend_posting_enabled is True


def test_dividend_posting_configured_in_production(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STOCK_DIVIDEND_POSTING_ENABLED", "true")
    settings = _settings(
        env="prod",
        price_source="kraken",
        database_ssl_ca_file=create_test_ca(tmp_path),
        stock_actions_enabled=True,
        stock_dividend_launch_date=date(2028, 2, 29),
        stock_actions_coverage_start="2026-01-01T00:00:00Z",
        alpaca_api_key="test-key",
        alpaca_secret_key="test-secret",
    )
    assert settings.stock_dividend_posting_enabled


@pytest.mark.parametrize("actions,launch_date", [(False, date(2028, 2, 29)), (True, None)])
def test_posting_requires_actions_and_launch_date(actions, launch_date) -> None:
    with pytest.raises(
        ValidationError, match="dividend posting requires actions and a launch date"
    ):
        _settings(
            stock_dividend_posting_enabled=True,
            stock_actions_enabled=actions,
            stock_dividend_launch_date=launch_date,
            stock_actions_coverage_start="2026-01-01T00:00:00Z",
            alpaca_api_key="test-key",
            alpaca_secret_key="test-secret",
        )


def test_fake_source_refused_in_prod() -> None:
    with pytest.raises(ValidationError, match="price_source 'fake' is not allowed in prod"):
        _settings(env="prod", price_source="fake")


@pytest.mark.parametrize("env", ["dev", "test"])
def test_fake_source_allowed_outside_prod(env: str) -> None:
    assert _settings(env=env, price_source="fake").price_source == "fake"


def test_database_url_must_be_asyncpg() -> None:
    with pytest.raises(ValidationError, match="must start with 'postgresql\\+asyncpg://'"):
        SchedulerSettings(env="test", database_url="postgresql://u@h/db", redis_url=REDIS)


def test_urls_are_not_in_repr() -> None:
    text = repr(_settings())
    assert "pw" not in text


@pytest.mark.parametrize("name", ["price_max_move", "price_confirm_tolerance"])
@pytest.mark.parametrize("value", ["0", "1", "-0.1", "1.5"])
def test_fractions_must_be_between_0_and_1(name: str, value: str) -> None:
    with pytest.raises(ValidationError, match=f"{name} must be > 0 and < 1"):
        _settings(**{name: Decimal(value)})


def test_confirm_polls_at_least_2() -> None:
    with pytest.raises(ValidationError, match="price_confirm_polls must be >= 2"):
        _settings(price_confirm_polls=1)
    assert _settings(price_confirm_polls=2).price_confirm_polls == 2


def test_poll_interval_at_least_10() -> None:
    with pytest.raises(ValidationError, match="price_poll_interval_seconds must be >= 10"):
        _settings(price_poll_interval_seconds=9)
    assert _settings(price_poll_interval_seconds=10).price_poll_interval_seconds == 10


def test_unknown_env_refused() -> None:
    with pytest.raises(ValidationError):
        _settings(env="staging")
