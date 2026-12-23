"""Guard the certificate generator's input inventory checks."""

import json

import pytest
from research.station import falsify_wind


def test_duplicate_frame_inventory_rejected(tmp_path, monkeypatch):
    raw, replay, out = (tmp_path / name for name in ("raw", "replay", "out"))
    frame = {"sha": "frame", "rows": [], "status": "match"}
    raw.write_text(json.dumps(frame) + "\n" + json.dumps(frame) + "\n")
    replay.write_text(json.dumps(frame) + "\n")
    monkeypatch.setattr(falsify_wind, "frozen_report", lambda _: {"raw": "expected"})
    monkeypatch.setattr(
        falsify_wind, "digest", lambda p: "expected" if p == raw else "449d73243f8101e8ce36165fc98ed85f40d140ebff4ddff22d874d0a7fcc2a47"
    )
    with pytest.raises(ValueError, match="duplicate or mismatched"):
        falsify_wind.generate(tmp_path, raw, replay, tmp_path, out)
    assert not out.exists()
