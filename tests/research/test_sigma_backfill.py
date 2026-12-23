"""Exercise the actual collector loop without network access or sleeping."""

import json
from datetime import UTC, datetime, timedelta
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest
from research.station import sigma_collect as c


def test_server_cooldown():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    for header in ("10800", "Tue, 01 Dec 2026 03:00:00 GMT"):
        assert c.next_attempt(now, header, 1) == now + timedelta(hours=3)
    assert c.next_attempt(now, "1", 3) == now + timedelta(hours=4)
    with pytest.raises(ValueError):
        c.next_attempt(now, "bad", 1)


def test_retry_budget_and_restart(monkeypatch, tmp_path):
    class Clock(datetime):
        current = c.day("20261201")

        @classmethod
        def now(cls, tz):
            return cls.current

        @classmethod
        def sleep(cls, seconds):
            cls.current += timedelta(seconds=seconds)

    calls = []

    def request(cmd, **kwargs):
        calls.append(Clock.current)
        return CompletedProcess(cmd, 22, b"429\n")

    args = SimpleNamespace(output=tmp_path, start=Clock.current, end=Clock.current, max_files=5, max_bytes=100000)
    monkeypatch.setattr(c, "datetime", Clock)
    monkeypatch.setattr(c.time, "sleep", Clock.sleep)
    monkeypatch.setattr(c.subprocess, "run", request)
    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))
    with pytest.raises(RuntimeError, match="retry budget"):
        c.collect(args)
    ledger = tmp_path / ".sigma-collect.json"
    state = json.loads(ledger.read_text())
    assert state["pending"] is None and state["files"] == {} and state["days"]["2026-12-01"]["requests"] == 4
    c.collect(args)
    assert calls == [args.start + timedelta(hours=h) for h in (0, 1, 3, 7, 15)]
    assert json.loads(ledger.read_text())["days"]["2026-12-01"]["requests"] == 5
