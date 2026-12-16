import zipfile

import pytest
from research.wind_trace import replay


def test_missing_cross_scan_ledger_prevents_export(tmp_path, monkeypatch):
    monkeypatch.setattr(replay.live, "saved_jobs", lambda root: [])
    monkeypatch.setattr(replay.scans, "available", lambda root: [])
    assert replay.export(tmp_path)["status"] == "unavailable"


def test_replay_rejects_unsafe_archive_members(tmp_path):
    with zipfile.ZipFile(tmp_path / "evidence.zip", "w") as archive:
        archive.writestr("../escape", "bad")
    with pytest.raises(ValueError, match="Unexpected archive members"):
        replay.verify(tmp_path)


def test_missing_archive_is_explicit(tmp_path):
    assert replay.verify(tmp_path)["status"] == "unavailable"


def test_mismatched_ambiguity_ledger_blocks_export(tmp_path, monkeypatch):
    monkeypatch.setattr(replay.live, "saved_jobs", lambda root: [])
    monkeypatch.setattr(replay.scans, "available", lambda root: [])
    folder = tmp_path / "matches"
    folder.mkdir()
    (folder / "cross-scan-ambiguity.parquet").write_bytes(b"replacement")
    (folder / "summary.json").write_text('{"ambiguity_sha256":"old"}')
    result = replay.export(tmp_path)
    assert result["status"] == "unavailable" and "fresh match" in result["reason"]
