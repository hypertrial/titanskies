from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from ingest.blob_store import BlobFrameStore, _read_limited
from ingest.context_contracts import validate_context_manifest
from ingest.context_publish import previous_context, publish_integrated_frame, put_asset
from ingest.http import _content_length_exceeds
from ingest.local_store import LocalFrameStore
from ingest.sources.context_http import FIREWORK_HOSTS, get
from tests.python.test_blob_store import _http, _session, _settings

DEMO_ROOT = Path("public/demo")


def _demo_manifest() -> dict:
    pointer = json.loads((DEMO_ROOT / "context/latest.json").read_text(encoding="utf-8"))
    return json.loads((DEMO_ROOT / pointer["manifestPath"]).read_text(encoding="utf-8"))


def test_blob_redirect_response_is_not_success() -> None:
    store = BlobFrameStore(_settings())
    redirect = _http(302, b'{"version": 8}')
    with patch("ingest.blob_store._blob_session", return_value=_session(get=lambda *a, **k: redirect)):
        with pytest.raises(RuntimeError, match="302"):
            store.get_bytes("context/latest.json")
        with pytest.raises(RuntimeError, match="302"):
            store.get_authoritative_json("context/latest.json")


def test_malformed_content_length_is_ignored_streamed_cap_still_applies() -> None:
    fake = _http(200, b"hello", headers={"Content-Length": "abc"})
    assert _read_limited(fake, 1000) == b"hello"
    assert _content_length_exceeds("abc", 10) is False
    assert _content_length_exceeds("9999", 10) is True


def test_previous_context_rejects_bogus_pointer_then_accepts_valid_demo(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path)
    shutil.copytree(DEMO_ROOT / "context", tmp_path / "context")
    pointer = json.loads((tmp_path / "context/latest.json").read_text(encoding="utf-8"))
    manifest_path = pointer["manifestPath"]
    # Control: valid demo pointer (URL suffix + digest) is accepted.
    fixed = dict(pointer)
    fixed["manifestUrl"] = store.url_for(manifest_path)
    store.put_json("context/latest.json", fixed, cache_seconds=60, overwrite=True)
    previous, previous_path = previous_context(store)
    assert previous is not None and previous_path == manifest_path
    # Bogus version/URL/updatedAt must be rejected.
    store.put_json(
        "context/latest.json",
        {"version": 999, "manifestUrl": "https://attacker.example/nope.json", "manifestPath": manifest_path, "updatedAt": "bogus"},
        cache_seconds=60,
        overwrite=True,
    )
    assert previous_context(store) == (None, manifest_path)


def test_manifest_validator_rejects_external_asset_urls() -> None:
    manifest = _demo_manifest()
    manifest["forecast"]["frames"][0]["textureUrl"] = "https://attacker.example/evil.png"
    with pytest.raises(ValueError, match="texture"):
        validate_context_manifest(manifest)


def test_frame_reuse_rejects_external_asset_urls(tmp_path: Path) -> None:
    manifest = _demo_manifest()
    frame = dict(manifest["forecast"]["frames"][0])
    frame["textureUrl"] = "https://attacker.example/evil.png"
    store = LocalFrameStore(tmp_path)
    with pytest.raises(ValueError, match="reused texture"):
        publish_integrated_frame(store, frame)


def test_asset_url_requires_local_demo_or_blob_store_host() -> None:
    from ingest.context_contracts import _require_asset_url

    _require_asset_url("/data/context/assets/0123456789abcdef0123/best.png", "texture")
    _require_asset_url("https://store.public.blob.vercel-storage.com/context/assets/0123456789abcdef0123/best.png", "texture")
    with pytest.raises(ValueError, match="texture"):
        _require_asset_url("https://attacker.example/context/assets/0123456789abcdef0123/best.png", "texture")
    with pytest.raises(ValueError, match="texture"):
        _require_asset_url("http://store.public.blob.vercel-storage.com/context/assets/0123456789abcdef0123/best.png", "texture")


def test_put_asset_rejects_non_ts_grammar_names(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path)
    with pytest.raises(ValueError, match="invalid asset name"):
        put_asset(store, "foo_bar.png", b"{}", "application/json")
    with pytest.raises(ValueError, match="invalid asset name"):
        put_asset(store, "UPPER.json", b"{}", "application/json")
    assert put_asset(store, "best.png", b"{}", "application/json").endswith("/best.png")


def test_per_provider_hosts_reject_cross_provider_urls() -> None:
    with pytest.raises(ValueError, match="blocked host"):
        get("https://services3.arcgis.com/evil", hosts=FIREWORK_HOSTS)


def test_previous_context_rejects_foreign_manifest_urls(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path)
    shutil.copytree(DEMO_ROOT / "context", tmp_path / "context")
    pointer = json.loads((tmp_path / "context/latest.json").read_text(encoding="utf-8"))
    pointer["manifestUrl"] = f"https://evil.example/{pointer['manifestPath']}"
    store.put_json("context/latest.json", pointer, cache_seconds=60, overwrite=True)
    previous, previous_path = previous_context(store)
    assert previous is None and previous_path == pointer["manifestPath"]


def test_sinaica_stale_rate_is_clamped(monkeypatch: pytest.MonkeyPatch) -> None:
    from ingest.config import Settings

    monkeypatch.setenv("SINAICA_STALE_RATE", "nan")
    assert Settings.from_env().sinaica_stale_rate == 0.85
    monkeypatch.setenv("SINAICA_STALE_RATE", "85")
    assert Settings.from_env().sinaica_stale_rate == 1.0
    monkeypatch.setenv("SINAICA_STALE_RATE", "0.25")
    assert Settings.from_env().sinaica_stale_rate == 0.25
