from itertools import product

import pytest
from research.station.falsify import EMPTY, classify, consensus, merge, observed, score, variants
from research.station.falsify_cert import bits

T = "202612190400"
A = (27000, 1200, 10000, 995000)
B = (26000, None, None, 991100)


def candidate(v, rank=""):
    return {"header": "ISAI01 SBBR 190400" + rank, "pred": {"flat": v}}


def test_version_choice_is_global():
    base = candidate(A)
    high = candidate(B, " CCD")
    answer = (26000, 1200, 10000, 991100)
    for g in ([base, high], [high, base]):
        assert merge(g, "flat") == answer
    assert merge([base, high, candidate(A, " CCD")], "flat") == EMPTY
    assert merge([base, candidate(A, " RRA")], "flat") == EMPTY
    assert merge([base, dict(high, header="ISAI02 SBBR 190400 CCD")], "flat") == EMPTY
    assert consensus([A, B]) == EMPTY
    assert classify(A, answer, (1, 2)) == "match"
    assert classify(B, answer, (1, 2)) == "unavailable"
    assert classify(A, answer, (0, 1, 2)) == "different"


def test_duplicate_ambiguous():
    assert observed([]) == ("absent", EMPTY)
    r = (("site", 1, 2), 1, 0, "numeric")
    assert observed([r, r]) == ("ambiguous", EMPTY)
    assert observed([r])[1] == (None, 0, None, None)
    assert bits(b"\x00\xff", 3, 10) == "255 3"
    with pytest.raises(ValueError):
        bits(b"x", 2, 7)


def test_order_exhaustive():
    for widths in product((1, 2), repeat=5):
        rows = [
            [sid, T, 9 if w == 2 else None, [[27315 + sid, 10 * sid + k, 5, 9888] for k in range(w)]] for sid, w in enumerate(widths, 1)
        ]
        got = list(variants(dict(rows=rows, sha="frame", header="ISAI01 SBBR 190400")))
        for i, (key, r) in enumerate(got):
            assert key == (i + 1, T)
            donor = next(j for j in range(5) if sum(widths[: j + 1]) > i)
            k = i - sum(widths[:donor])
            assert (r["origin"], r["occ"]) == (donor + 1, k + 1)
            assert r["pred"]["flat"][1] == 100 * (10 * (donor + 1) + k)


def test_neutral_target_and_missing_state(tmp_path):
    rows = [[1, T, None, [[30000, 10, 20, 9000]]], [2, T, None, [[None, None, None, None]]]]
    groups = {k: [r] for k, r in variants(dict(rows=rows, sha="f", header="ISAI01 SBBR 190400"))}
    groups[1, T].append(dict(groups[1, T][0], bad_target=True))
    pub = {(1, T): [("x", 0, 20000, "numeric")], (2, T): [("y", 1, None, "flagged")], (3, T): [("z", 3, 0, "numeric")]}
    s = score(groups, pub, "21", tmp_path)
    assert s["ambiguous_target/available"] == s["publication_only"] == 1
    assert s["coverage/flat/wind_speed/missing/flagged"] == 1
    assert s["coverage/flat/temperature/missing/no_source_field"] == 1


def test_census_rejects_lost_record(tmp_path):
    from research.station.falsify import digest
    from research.station.falsify_cert import verified_rows

    p = tmp_path / "18.jsonl"
    p.write_text('{"sid":1,"stamp":"t"}\n')
    report = {"18": {"join/available": 1}, "census_sha256": {"18": digest(p)}}
    assert len(verified_rows(tmp_path, report, "18")) == 1
    p.write_text("")
    with pytest.raises(ValueError, match="digest"):
        verified_rows(tmp_path, report, "18")


def test_priority_preserves_december(tmp_path):
    from research.station.sigma_collect import day, schedule

    p = tmp_path / "priority.csv"
    p.write_text("observation_utc,priority\n" + "".join(f"202610{1 + i // 24:02}{i % 24:02}00,1\n" for i in range(37)))
    queue = schedule(day("20261201"), day("20261220"), p)
    assert len(queue) == len(set(queue)) == 518
    assert [t.hour for t in queue[:6]] == [13, 14, 15, 16, 17, 18]
    assert sum(t.month == 12 for t in queue) == 480


def test_historical_gap_does_not_block_december(tmp_path, monkeypatch):
    import json
    from subprocess import CompletedProcess
    from types import SimpleNamespace

    from research.station import sigma_collect as c

    first = c.day("20261201")
    monkeypatch.setattr(c, "schedule", lambda *a: [c.day("20261010"), first])
    monkeypatch.setattr(c, "spacing", lambda _: 0)
    monkeypatch.setattr(c, "stamp", lambda: "2020-01-01T00:00:00+00:00")
    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))

    def request(cmd, **kwargs):
        from pathlib import Path

        path = Path(cmd[cmd.index("-o") + 1])
        if path.parent.name == "historical":
            return CompletedProcess(cmd, 22, b"404\n")
        path.write_bytes(b"\x01\r\r\nISXX01 EGRR 010000\r\r\nBUFR\x00\x00\x0c\x047777")
        return CompletedProcess(cmd, 0, b"200\n")

    monkeypatch.setattr(c.subprocess, "run", request)
    c.collect(SimpleNamespace(output=tmp_path, start=first, end=first, max_files=5, max_bytes=20000))
    state = json.loads((tmp_path / ".sigma-collect.json").read_text())
    assert state["unavailable"]["historical/2026101000.bufr"]["status"] == "404"
    assert list(state["files"]) == ["2026120100.bufr"]
    assert state["pending"] is None


def test_replay_does_not_overwrite_existing(tmp_path):
    from research.station.falsify_bits import run

    (tmp_path / "manifest.sha256").write_text("".join(f"{'a' * 64}  {i:010}.bufr\n" for i in range(56)))
    original = tmp_path / "replay.jsonl"
    original.write_text("protected")
    with pytest.raises(FileExistsError):
        run(tmp_path, original, tmp_path)
    assert original.read_text() == "protected"


def test_frozen_inventory_and_census_cannot_self_authorize(tmp_path):
    import json

    from research.station.falsify import digest, frozen_manifest, frozen_report

    (tmp_path / "manifest.sha256").write_text("")
    with pytest.raises(ValueError, match="frozen manifest"):
        frozen_manifest(tmp_path)
    empty = tmp_path / "21.jsonl"
    empty.write_bytes(b"")
    (tmp_path / "report.json").write_text(json.dumps({"21": {"join/available": 0}, "census_sha256": {"21": digest(empty)}}))
    with pytest.raises(ValueError, match="frozen expanded census"):
        frozen_report(tmp_path)


def test_historical_gap_restart_and_recovery(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from subprocess import CompletedProcess
    from types import SimpleNamespace

    from research.station import sigma_collect as c

    historic = c.day("20261010")
    first = c.day("20261201")
    name = "historical/2026101000.bufr"
    monkeypatch.setattr(c, "schedule", lambda *a: [historic])
    monkeypatch.setattr(c.shutil, "disk_usage", lambda _: SimpleNamespace(free=c.RESERVE + 100000))
    ledger = tmp_path / ".sigma-collect.json"
    args = SimpleNamespace(output=tmp_path, start=first, end=first, max_files=5, max_bytes=20000)
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **kw: CompletedProcess(a, 22, b"410\n"))
    c.collect(args)
    before = ledger.read_bytes()
    monkeypatch.setattr(c.time, "sleep", lambda _: pytest.fail("repeated historical request"))
    c.collect(args)
    assert ledger.read_bytes() == before
    state = json.loads(before)
    state["unavailable"][name]["at"] = "2020-01-01T00:00:00+00:00"
    state["last_request"] = state["last_response"] = None
    ledger.write_text(json.dumps(state))

    def request(cmd, **kwargs):
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"\x01\r\r\nISXX01 EGRR 010000\r\r\nBUFR\x00\x00\x0c\x047777")
        return CompletedProcess(cmd, 0, b"200\n")

    monkeypatch.setattr(c.subprocess, "run", request)
    c.collect(args)
    state = json.loads(ledger.read_text())
    assert name in state["files"] and name not in state["unavailable"]
