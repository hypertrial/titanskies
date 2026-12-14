from __future__ import annotations

import json
from email.message import Message
from io import BytesIO
from typing import Any

import pytest

import api.fire as fire_api
from api.fire import handler
from ingest.config import Settings
from ingest.fire.worker import run_fire_ingest
from ingest.local_store import LocalFrameStore

SECRET = "secret-secret-secret"


def _invoke(monkeypatch: pytest.MonkeyPatch, *, authorization: str | None = None, run: Any = None, method: str = "GET") -> Any:
    monkeypatch.setattr("ingest.cron.load_env_files", lambda: None)
    monkeypatch.setattr("ingest.config.load_env_files", lambda: None)
    if run is not None:
        monkeypatch.setattr("api.fire._run", run)
    instance = handler.__new__(handler)
    headers = Message()
    if authorization is not None:
        headers["Authorization"] = authorization
    instance.headers = headers
    instance.wfile = BytesIO()
    instance.request_version = "HTTP/1.1"
    instance.client_address = ("127.0.0.1", 0)
    instance.command = method
    instance.requestline = f"{method} /api/fire HTTP/1.1"
    instance.close_connection = False
    getattr(instance, f"do_{method}")()
    head, _, body = instance.wfile.getvalue().partition(b"\r\n\r\n")
    status = int(head.split(b"\r\n", 1)[0].split()[1])
    return status, json.loads(body) if body else None


@pytest.fixture(autouse=True)
def cron_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRON_SECRET", SECRET)


@pytest.mark.parametrize("authorization", [None, "", "Bearer wrong", "Bearer short"])
def test_fire_cron_rejects_invalid_auth_without_running(monkeypatch: pytest.MonkeyPatch, authorization: Any) -> None:
    calls: list[object] = []
    status, payload = _invoke(monkeypatch, authorization=authorization, run=lambda settings: calls.append(settings))
    assert status == 401
    assert payload == {"ok": False, "error": "Unauthorized"}
    assert calls == []


def test_fire_cron_get_runs_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    def run(settings: Any) -> dict[str, Any]:
        calls.append(settings)
        return {"ok": True, "processed": 1}

    status, payload = _invoke(monkeypatch, authorization=f"Bearer {SECRET}", run=run)
    assert status == 200
    assert payload == {"ok": True, "processed": 1}
    assert len(calls) == 1


def test_fire_run_uses_blob_checkpoint_in_blob_mode(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    captured: dict[str, Any] = {}

    def fake_run(_store: Any, _contract: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"ok": True}

    class FakeStore:
        pass

    monkeypatch.setattr("ingest.local_store.open_store", lambda _settings: FakeStore())
    monkeypatch.setattr("ingest.fire.worker.run_fire_ingest", fake_run)
    settings = Settings(
        storage_backend="blob",
        blob_token="t" * 20,
        blob_store_id="store",
        public_blob_base_url="https://store.public.blob.vercel-storage.com",
    )
    result = fire_api._run(settings)
    assert result == {"ok": True}
    assert captured["checkpoint_store_path"] == "fire/checkpoint.json"
    assert "checkpoint_path" not in captured or captured.get("checkpoint_path") is None
    assert str(captured["cache_dir"]).startswith("/tmp")


def test_worker_store_backed_checkpoint_roundtrip(tmp_path: Any) -> None:
    from ingest.fire.policies import load_contract

    store = LocalFrameStore(tmp_path / "data")
    contract = load_contract()
    kwargs = {
        "cache_dir": tmp_path / "cache",
        "checkpoint_store_path": "fire/checkpoint.json",
        "git_revision": "test",
        "lister": lambda _c, _p: [],
    }
    first = run_fire_ingest(store, contract, **kwargs)
    assert first["ok"] is True
    saved = store.get_text("fire/checkpoint.json")
    assert saved is not None
    assert json.loads(saved)["version"] == 1
    second = run_fire_ingest(store, contract, **kwargs)
    assert second["ok"] is True
