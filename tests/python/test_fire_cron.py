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


def test_fire_run_uses_hourly_worker_in_blob_mode(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    captured: dict[str, Any] = {}

    def fake_run(_store: Any, _contract: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"ok": True}

    class FakeStore:
        def get_authoritative_json(self, _path: str) -> None:
            return None

        def list_prefix(self, _path: str) -> list[str]:
            return []

    monkeypatch.setattr("ingest.local_store.open_store", lambda _settings: FakeStore())
    monkeypatch.setattr("ingest.fire.worker.run_hourly_ingest", fake_run)
    for name in ("FIRE_BUDGET_SECRET", "FIRE_BUDGET_ID", "FIRE_PROJECT_ID", "FIRE_TEAM_ID"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("FIRE_INGEST_ENABLED", "true")
    settings = Settings(
        storage_backend="blob",
        blob_token="t" * 20,
        blob_store_id="store",
        public_blob_base_url="https://store.public.blob.vercel-storage.com",
    )
    monkeypatch.delenv("TITANSKIES_GIT_REV", raising=False)
    assert not fire_api._run(settings)["ok"] and not captured
    monkeypatch.setenv("TITANSKIES_GIT_REV", "a" * 40)
    result = fire_api._run(settings)
    metrics = json.loads(capsys.readouterr().out)
    assert metrics["kind"] == "fire" and "cpuSeconds" in metrics and "storageWrites" in metrics
    assert captured["git_revision"] == "a" * 40
    assert result == {"ok": True}
    assert "checkpoint_path" not in captured
    assert str(captured["cache_dir"]).startswith("/tmp")


@pytest.mark.parametrize(("environment", "expected"), [("preview", "disabled"), ("production", None)])
def test_hosted_local_backend_cannot_run_ingestion(monkeypatch: pytest.MonkeyPatch, environment: str, expected: str | None) -> None:
    monkeypatch.setenv("VERCEL_ENV", environment)
    monkeypatch.setenv("FIRE_INGEST_ENABLED", "true")
    monkeypatch.setattr("ingest.local_store.open_store", lambda _settings: pytest.fail("unexpected store access"))
    result = fire_api._run(Settings(storage_backend="local"))
    if expected:
        assert result == {"ok": True, "outcome": expected}
    else:
        assert result == {"ok": False, "error": "hosted ingestion requires Blob"}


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


def test_deployment_has_one_hourly_cron_and_no_legacy_runtime() -> None:
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    config = json.loads((root / "vercel.json").read_text())
    assert config["crons"] == [{"path": "/api/fire", "schedule": "10 * * * *"}]
    assert set(config["functions"]) == {"api/fire.py", "api/fire_budget.py"}
    assert config["functions"]["api/fire.py"]["maxDuration"] == 360
    assert not (root / "api/context.py").exists()
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    assert "legacy" not in project["optional-dependencies"]
    all_deps = list(project["dependencies"]) + [dep for extra in project["optional-dependencies"].values() for dep in extra]
    assert not any(dep.lower().startswith("pillow") for dep in all_deps)
    # The research tools read BUFR files with ecCodes; the deployed service must not install it.
    for extra in ("", *(name for name in project["optional-dependencies"] if name != "research")):
        deps = project["optional-dependencies"][extra] if extra else project["dependencies"]
        assert not any(dep.lower().startswith("eccodes") for dep in deps)
    assert not any(dep.lower().startswith("tifffile") for dep in project["dependencies"])
    assert any(dep.lower().startswith("tifffile") for dep in project["optional-dependencies"]["research"])
