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


def test_adaptive_spacing_persists():
    state = {"gap": 430, "floor": 290}
    for expected in (430, 370, 370, 310, 310, 290, 290, 290):
        c.pace(state, False)
        assert c.spacing(state) == expected
    c.pace(state, True)
    assert c.spacing(state) == 580
    state = json.loads(json.dumps(state))
    for _ in range(60):
        c.pace(state, False)
    assert c.spacing(state) == 320
    assert c.spacing({"gap": 1, "floor": 1}) == 290


def test_snapshot_verification_and_final_reconciliation(tmp_path, monkeypatch):
    from research.station import sigma_progress as progress

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    assert len(progress.expected("20261201", "20261220")) == 480
    names = progress.expected("20261201", "20261201")
    ledger = inputs / ".sigma-collect.json"
    files = {}
    for name in names:
        path = inputs / name
        path.write_bytes(b"\x01\r\r\n011 \r\r\nISND11 UMRR 161900 CCA\r\r\nBUFR\x00\x00\x0c\x047777")
        files[name] = {"size": path.stat().st_size, "sha256": c.digest(path)}
    ledger.write_text(json.dumps({"pending": None, "files": files}))
    monkeypatch.setattr(progress.sigma_world, "decode", lambda *_: ("single", []))
    monkeypatch.setattr(progress.shutil, "disk_usage", lambda _: SimpleNamespace(free=10**11))
    progress.watch(tmp_path, names)
    assert len(list((tmp_path / "progress-v2").glob("*.sha256"))) == 24
    progress.reconcile(inputs, names)
    with pytest.raises(ValueError, match="incomplete"):
        progress.reconcile(inputs, progress.expected("20261201", "20261202"))
    path.write_bytes(path.read_bytes().replace(b"CCA", b"CCB"))
    with pytest.raises(ValueError, match="mismatch"):
        progress.reconcile(inputs, names)


def test_slow_response_delay_survives_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "RECOVERY_TARGET", 130)  # Exercise the independent response guard.
    now = datetime.now(UTC)
    state = dict(
        version=1,
        pending=None,
        days={},
        files={},
        gap=130,
        last_request=(now - timedelta(seconds=130)).isoformat(),
        last_response=(now - timedelta(seconds=85)).isoformat(),
    )
    c.save(tmp_path / ".sigma-collect.json", state)

    def stop(seconds):
        assert 32 < seconds <= 35
        raise RuntimeError("waiting for response gap")

    monkeypatch.setattr(c.time, "sleep", stop)
    monkeypatch.setattr(c.subprocess, "run", lambda *_a, **_kw: pytest.fail("early request"))
    with pytest.raises(RuntimeError, match="response gap"):
        c.collect(SimpleNamespace(output=tmp_path, start=now, end=now, max_files=1, max_bytes=1024))


def test_sparse_wind_counts_are_numeric(tmp_path):
    import csv

    from research.station.sigma_totals import report

    (tmp_path / "country-results.csv").write_text("country,name,edition,hits\nLV,Latvia,18,1\n")
    header = "ed,country,stamp,sid,donor,occurrence,code,outcome,wind,primary_wind_hits,statistic_wind_hits\n"
    absent = "18,,202612201200,26229,26422,2,9,absent,unresolved,,\n"
    match = "21,LV,202612191900,26229,26422,2,9,match,match,0,2\n"
    (tmp_path / "cases.csv").write_text(header + absent * 30000 + match)
    report(tmp_path, tmp_path)
    with (tmp_path / "countries.csv").open() as stream:
        first, second = csv.DictReader(stream)
    assert first["wind_pairs"] == "0"
    assert second["wind_pairs"] == second["statistic_ties"] == "1"
    assert second["primary_ties"] == "0"
