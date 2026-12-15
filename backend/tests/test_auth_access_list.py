import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from tests.helpers import OutboxSender, csrf_headers, request_and_get_code, sign_in, unique_email


@pytest.fixture
def allowed_file(
    tmp_path: Path, running_app: FastAPI, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Path:
    file = tmp_path / "allowed-emails.txt"
    monkeypatch.setattr(
        running_app.state,
        "settings",
        settings.model_copy(update={"auth_allowed_emails_file": str(file)}),
    )
    return file


async def test_live_list_changes_stock_access_without_revoking_the_session(
    auth_client: httpx.AsyncClient, outbox: OutboxSender, allowed_file: Path
) -> None:
    email = unique_email()
    await sign_in(auth_client, outbox, email)
    response = await auth_client.get("/api/v2/stock-access")
    assert response.status_code == 200 and response.json() == {"allowed": False}
    assert "no-store" in response.headers["Cache-Control"]

    replacement = allowed_file.with_suffix(".new")
    await asyncio.to_thread(replacement.write_text, f"  {email.upper()} \n\n", encoding="utf-8")
    await asyncio.to_thread(replacement.replace, allowed_file)
    assert (await auth_client.get("/api/v2/stock-access")).json() == {"allowed": True}

    await asyncio.to_thread(allowed_file.unlink)
    assert (await auth_client.get("/api/v2/stock-access")).json() == {"allowed": False}
    assert (await auth_client.get("/api/v2/me")).json() == {"email": email}
    assert (
        await auth_client.post("/api/v1/auth/refresh", headers=await csrf_headers(auth_client))
    ).status_code == 204


async def test_removal_before_verification_still_allows_sign_in(
    auth_client: httpx.AsyncClient, outbox: OutboxSender, allowed_file: Path
) -> None:
    email = unique_email()
    await asyncio.to_thread(allowed_file.write_text, email, encoding="utf-8")
    code = await request_and_get_code(auth_client, outbox, email)
    await asyncio.to_thread(allowed_file.unlink)
    response = await auth_client.post(
        "/api/v2/auth/verify-code",
        json={"email": email, "code": code},
        headers=await csrf_headers(auth_client),
    )
    assert response.status_code == 200 and response.json() == {"email": email}
    assert (await auth_client.get("/api/v2/stock-access")).json() == {"allowed": False}


@pytest.mark.parametrize("bad_data", [b"", b"user@example.com\ninvalid", b"\xff", b" " * 16385])
async def test_invalid_file_disables_only_stock_access(
    auth_client: httpx.AsyncClient, outbox: OutboxSender, allowed_file: Path, bad_data: bytes
) -> None:
    await asyncio.to_thread(allowed_file.write_bytes, bad_data)
    await sign_in(auth_client, outbox, unique_email())
    assert (await auth_client.get("/api/v2/stock-access")).json() == {"allowed": False}
    assert (await auth_client.get("/api/v1/prices")).status_code == 200
    assert (await auth_client.get("/api/v2/bonds")).status_code == 200
    assert (await auth_client.get("/api/v2/metals")).status_code == 200


async def test_production_requires_configured_file_for_stocks(
    running_app: FastAPI,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    auth_client: httpx.AsyncClient,
    outbox: OutboxSender,
) -> None:
    monkeypatch.setattr(running_app.state, "settings", settings.model_copy(update={"env": "prod"}))
    await sign_in(auth_client, outbox, unique_email())
    assert (await auth_client.get("/api/v2/stock-access")).json() == {"allowed": False}
    assert (await auth_client.get("/api/v1/stocks")).status_code == 409
