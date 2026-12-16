import zipfile
from datetime import UTC, date, datetime
from types import SimpleNamespace

import duckdb
import pytest
from research.wind_trace import cli, independent, inputs, live, match, replay, report, store


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    p = tmp_path / "study"
    p.mkdir()
    return p


def test_schedule_and_boundary(root):
    plan = live.freeze(root, date(2026, 12, 15))
    assert plan["days"][-1] == "2026-12-22"
    assert len(plan["days"]) == 8
    assert sum(1 for s in live.NETWORKS for _, _, stream in live.expected(plan["days"][0], s) if stream != "prepbufr") == 40
    assert not cli.finalize(root, plan, datetime(2026, 12, 25, 23, 59, tzinfo=UTC))
    assert cli.finalize(root, plan, datetime(2026, 12, 26, tzinfo=UTC))
    with pytest.raises(ValueError):
        live.freeze(root, date(2026, 12, 16))
    p = root / "plan.json"
    p.write_text(p.read_text().replace("2026-12-22", "2026-12-23"))
    with pytest.raises(ValueError):
        live.freeze(root)


def test_failed_calculation_cannot_seal_or_publish_stale_results(root, monkeypatch):
    monkeypatch.setattr(cli, "decode", lambda *_: {})
    monkeypatch.setattr(cli, "match", lambda *_: 1 / 0)
    monkeypatch.setattr(cli, "experiments", lambda *_: {})
    action = SimpleNamespace(action="tick", workers=1)
    result = cli.pipeline(root, action, live.freeze(root, date(2020, 1, 1)))
    assert not result["passed"] and "report" not in result
    assert not (root / "final.json").exists()


def test_storage_and_network_guards(root, monkeypatch):
    with pytest.raises(ValueError):
        store.check_url("https://evil.example/data")
    with pytest.raises(ValueError):
        store.inside(root, root / ".." / "escape")
    monkeypatch.setattr(store, "RETAIN", 65 * store.MIB)
    (root / "product").write_bytes(bytes(2 * store.MIB))
    with pytest.raises(OSError, match="Retained"):
        store.reserve(root, "live", "test", store.MIB)
    monkeypatch.setattr(store, "RETAIN", 30 * store.GIB)

    def offline(*args):
        raise OSError("No response")

    monkeypatch.setattr(store, "_request", offline)
    with pytest.raises(OSError, match="No response"):
        store.fetch(root, "https://www.ncei.noaa.gov/archive", root / "foo", 100, group="live")
    assert store.usage(root)["downloaded_or_reserved"] == 0


def test_wrong_body_and_changed_ranges(root, monkeypatch):
    class Reply:
        status_code = 200
        headers = {"Content-Length": "4"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, _):
            yield b"HTML"

    monkeypatch.setattr(store, "_request", lambda *args: Reply())
    url = "https://www.ncei.noaa.gov/archive"
    with pytest.raises(ValueError, match="signature"):
        store.fetch(root, url, root / "wind.bufr_d", 4, group="live")
    assert not (root / "wind.bufr_d").exists()
    Reply.status_code = 206
    Reply.headers["Content-Range"] = "bytes 1-4/10"
    with pytest.raises(OSError, match="range"):
        store.fetch(root, url, root / "wind", 4, span=(0, 3), group="live")
    assert not (root / "wind").exists()


def test_import_is_hash_bound_and_separate_from_live_coverage(root):
    source = root.parent / "wind"
    source.write_bytes(b"BUFRcandidate")
    row = dict(
        sha256=store.sha(source),
        day="2026-12-15",
        hour=0,
        system="rap",
        stream="satwnd",
        type="bufr",
        source_url="https://www.ncei.noaa.gov/wind",
    )
    receipt = root.parent / "receipt"
    store.save(receipt, row)
    assert inputs.ingest(root, source, receipt)["status"] == "imported"
    assert inputs.jobs(root)[0]["imported"]
    assert not live.saved_jobs(root)
    source.write_bytes(b"tamper")
    with pytest.raises(ValueError, match="digest"):
        inputs.ingest(root, source, receipt)
    with pytest.raises(ValueError):
        inputs.validate(dict(row, source_url=row["source_url"] + "?token=x"))


def test_independent_decoder_rejects_empty_or_broken_messages(root):
    p = root / "wind"
    p.write_bytes(b"BUFR\x00\x00\x40\x03")
    with pytest.raises(ValueError, match="Truncated"):
        list(independent.messages(p))
    with pytest.raises(ValueError):
        independent.Reader(b"X", 1, {}, {}).take(12)
    assert match.timing(1000, 1000.8, 1570, 0.500001) == "start_truncated"


def test_distinct_source_rows_exclude_cross_scan_collision(root):
    folder = root / "matches"
    folder.mkdir()
    sha = "a" * 64
    results = []
    with duckdb.connect() as db:
        for i in ("b", "c"):
            path = folder / (sha + "-" + i * 64 + ".parquet")
            db.execute(
                """copy (select 1 message, i as subset, i goes_index,1000.0 bufr_time_unix
              from range(2) a(i)) to ? (format parquet)""",
                [str(path)],
            )
            results.append(
                dict(
                    goes_sha=sha,
                    bufr_sha=i * 64,
                    matched=2,
                    record_file=path.name,
                    record_sha256=store.sha(path),
                    independent_reader_agreed=True,
                    scan_start=1000.8,
                    scan_end=1570.0,
                    system="rap",
                )
            )
        db.execute(
            """copy (select repeat(i,64) bufr_sha,1 message,1 as subset from (values ('b'),('c')) t(i))
                     to ? (format parquet)""",
            [str(folder / "cross-scan-ambiguity.parquet")],
        )
    ledger = folder / "cross-scan-ambiguity.parquet"
    summary = dict(results=results, ambiguity_sha256=store.sha(ledger))
    row = report.clocks(root, summary, {sha: dict(phase="screen", role="hourly", name="scan")}, {"b" * 64, "c" * 64})[0]
    assert row["links"] == 4
    assert row["floor_start"] == row["distinct_rows"] == 1
    assert row["midpoint"] == 0
    ledger.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Ambiguity"):
        report.clocks(root, summary, {}, {"b" * 64, "c" * 64})


def test_empty_export_retires_stale_tables(root):
    report.export_table(root, "scans", [{"value": 1}])
    assert (root / "scans.parquet").is_file()
    report.export_table(root, "scans", [])
    assert not (root / "scans.parquet").exists()
    assert not (root / "scans.csv").exists()


def test_never_execute_unknown_replay(root):
    with zipfile.ZipFile(root / "evidence.zip", "w") as z:
        for key in ("manifest.json", "wind.bufr", "goes.nc", "replay.py"):
            z.writestr(key, b"malicious")
    with pytest.raises(ValueError, match="Untrusted"):
        replay.verify(root)


def test_finalization_requires_current_replay(root, monkeypatch):
    monkeypatch.setattr(cli, "decode", lambda *_: {})
    monkeypatch.setattr(cli, "match", lambda *_: {})
    monkeypatch.setattr(cli, "experiments", lambda *_: {})
    monkeypatch.setattr(report, "run", lambda *args, **kw: {"final": kw["final"]})
    monkeypatch.setattr(replay, "export", lambda *_: {"status": "unavailable"})
    monkeypatch.setattr(cli, "verify", lambda *_: pytest.fail("reused stale evidence"))
    (root / "evidence.zip").write_bytes(b"old")
    action = SimpleNamespace(action="tick", workers=1)
    result = cli.pipeline(root, action, live.freeze(root, date(2020, 1, 1)))
    assert not result["passed"] and not result["report"]["final"]
    assert not (root / "final.json").exists()
