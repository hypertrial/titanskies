from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from email.message import Message
from io import BytesIO
from pathlib import Path

import pytest

from ingest.fire.budget import paused, record_event
from ingest.local_store import LocalFrameStore


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "FIRE_BUDGET_SECRET": "secret",
        "FIRE_BUDGET_ID": "budget",
        "FIRE_PROJECT_ID": "project",
        "FIRE_TEAM_ID": "team",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("FIRE_BUDGET_RESUME_AFTER", raising=False)
    monkeypatch.setenv("VERCEL_ENV", "production")


def event(threshold: int = 75, stamp: int | None = None) -> tuple[bytes, str]:
    body = json.dumps(
        {
            "type": "budget.reached",
            "createdAt": stamp or int(datetime.now(UTC).timestamp() * 1000),
            "payload": {
                "teamId": "team",
                "scope": "project",
                "scopeId": "project",
                "budgetId": "budget",
                "budgetAmount": 4,
                "thresholdPercent": threshold,
            },
        }
    ).encode()
    return body, hmac.new(b"secret", body, hashlib.sha1).hexdigest()  # noqa: S324


def test_guard_stops_and_requires_confirmed_resume(env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = LocalFrameStore(tmp_path)
    assert not paused(store)
    assert not record_event(store, *event(50))
    old = int((datetime.now(UTC) - timedelta(days=1)).timestamp() * 1000)
    assert record_event(store, *event(75, old))
    assert paused(store)
    monkeypatch.setenv("FIRE_BUDGET_RESUME_AFTER", (datetime.now(UTC) + timedelta(days=1)).isoformat())
    with pytest.raises(ValueError):
        paused(store)
    monkeypatch.setenv("FIRE_BUDGET_RESUME_AFTER", datetime.now(UTC).isoformat())
    assert not paused(store)
    assert not record_event(store, *event(100, old))
    assert not paused(store)
    assert record_event(store, *event(100))
    assert paused(store)


def test_guard_rejects_tampering_and_other_project(env: None, tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path)
    body, signature = event()
    with pytest.raises(ValueError):
        record_event(store, body, "wrong")
    wrong = body.replace(b'"project"', b'"other"')
    with pytest.raises(ValueError):
        record_event(store, wrong, hmac.new(b"secret", wrong, hashlib.sha1).hexdigest())  # noqa: S324
    assert not paused(store)


def test_out_of_order_events_cannot_erase_newer_stop(env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = LocalFrameStore(tmp_path)
    now = datetime.now(UTC)
    early = int((now - timedelta(days=2)).timestamp() * 1000)
    later = int((now - timedelta(days=1)).timestamp() * 1000)
    assert record_event(store, *event(100, later))
    assert record_event(store, *event(75, early))
    assert record_event(store, *event(75, early))
    monkeypatch.setenv("FIRE_BUDGET_RESUME_AFTER", (now - timedelta(hours=36)).isoformat())
    assert paused(store)
    assert not record_event(store, *event(75, early))
    assert paused(store)
    monkeypatch.setenv("FIRE_BUDGET_RESUME_AFTER", now.isoformat())
    assert not paused(store)


def test_bad_marker_fails_closed(env: None, tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path)
    store.put_json("fire/v2/pauses/invalid.json", {}, cache_seconds=60, overwrite=False)
    with pytest.raises(ValueError):
        paused(store)


def test_webhook_rejects_bad_signature_and_accepts_signed_event(env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from api.fire_budget import handler

    class Settings:
        storage_backend = "blob"

        @classmethod
        def from_env(cls) -> Settings:
            return cls()

    store = LocalFrameStore(tmp_path)
    monkeypatch.setattr("api.fire_budget.Settings", Settings)
    monkeypatch.setattr("api.fire_budget.open_store", lambda _settings: store)
    body, signature = event()

    def invoke(value: str) -> int:
        instance = handler.__new__(handler)
        instance.headers = Message()
        instance.headers["Content-Length"] = str(len(body))
        instance.headers["x-vercel-signature"] = value
        instance.rfile = BytesIO(body)
        instance.wfile = BytesIO()
        instance.request_version = "HTTP/1.1"
        instance.client_address = ("127.0.0.1", 0)
        instance.command = "POST"
        instance.requestline = "POST /api/fire_budget HTTP/1.1"
        instance.close_connection = False
        instance.do_POST()
        return int(instance.wfile.getvalue().split(b" ", 2)[1])

    assert invoke("wrong") == 400 and not paused(store)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert invoke(signature) == 400 and not paused(store)
    monkeypatch.setenv("VERCEL_ENV", "production")
    Settings.storage_backend = "local"
    assert invoke(signature) == 400 and not paused(store)
    Settings.storage_backend = "blob"
    assert invoke(signature) == 200 and paused(store)
