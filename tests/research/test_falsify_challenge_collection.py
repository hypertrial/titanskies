import json
from datetime import datetime, timedelta
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest
from research.station import sigma_collect as c


@pytest.mark.parametrize("header,seconds", [(b"7200", 7200), (b"bad-date", 86400), (b"", 0)])
def test_refusal_preserves_accounting_and_stops(tmp_path, monkeypatch, header, seconds):
    dates = [c.day(d) for d in ("20260824", "20261001", "20261201")]
    calls = []

    def deny(command, **kwargs):
        calls.append(command[-1])
        return CompletedProcess(command, 22, b"403\n" + header)

    monkeypatch.setattr(c, "schedule", lambda *a: dates)
    monkeypatch.setattr(c.subprocess, "run", deny)
    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))
    args = SimpleNamespace(start=dates[-1], end=dates[-1], output=tmp_path, max_files=5, max_bytes=100000, history_from=dates[1])
    with pytest.raises(RuntimeError, match="403"):
        c.collect(args)
    assert len(calls) == 1 and calls[0].endswith("IS_2026100100.bufr")
    ledger = json.loads((tmp_path / ".sigma-collect.json").read_bytes())
    assert not ledger.get("unavailable") and not ledger["files"] and ledger["pending"] is None
    assert sum(d["requests"] for d in ledger["days"].values()) == 1
    assert ledger["denials"] == [dict(name="historical/2026100100.bufr", at=ledger["last_response"], status="403")]
    if seconds:
        assert datetime.fromisoformat(ledger["retry_at"]) >= datetime.fromisoformat(ledger["last_response"]) + timedelta(seconds=seconds)
    else:
        assert not ledger.get("retry_at")


def test_cutoff_never_excludes_primary_window(tmp_path, monkeypatch):
    args = SimpleNamespace(
        start=c.day("20261201"), end=c.day("20261201"), output=tmp_path, max_files=1, max_bytes=100000, history_from=c.day("20270101")
    )
    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))
    monkeypatch.setattr(c.subprocess, "run", lambda cmd, **kw: CompletedProcess(cmd, 22, b"403\n"))
    with pytest.raises(RuntimeError, match="403"):
        c.collect(args)
    assert json.loads((tmp_path / ".sigma-collect.json").read_bytes())["denials"][0]["name"] == "2026120123.bufr"


@pytest.mark.parametrize("status,header,seconds", [(403, "7200", 7200), (429, "7200", 7200), (429, "bad", 86400)])
def test_partial_refusal_keeps_cooldown_across_recovery(tmp_path, monkeypatch, status, header, seconds):
    args = SimpleNamespace(start=c.day("20261201"), end=c.day("20261201"), output=tmp_path, max_files=2, max_bytes=100000)
    calls = []

    def request(cmd, **kwargs):
        calls.append(cmd[-1])
        (tmp_path / "2026120123.bufr.part").write_bytes(b"partial")
        return CompletedProcess(cmd, 22, f"{status}\n{header}".encode())

    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))
    monkeypatch.setattr(c.subprocess, "run", request)
    ledger = tmp_path / ".sigma-collect.json"
    with pytest.raises(RuntimeError, match=str(status)):
        c.collect(args)
    state = json.loads(ledger.read_bytes())
    assert state["pending"]
    assert datetime.fromisoformat(state["retry_at"]) >= datetime.fromisoformat(state["last_response"]) + timedelta(seconds=seconds)
    with pytest.raises(RuntimeError, match="interrupted request recovered"):
        c.collect(args)
    recovered = json.loads(ledger.read_bytes())
    assert recovered["retry_at"] == state["retry_at"] and recovered["pending"] is None
    assert sum(day["bytes"] for day in recovered["days"].values()) == 7
    assert not recovered["files"] and len(calls) == 1
