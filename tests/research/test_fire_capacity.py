"""Frame, sizing, v4 protocol and exact-input regressions with invented data only."""

import copy
import sys
from datetime import timedelta
from types import SimpleNamespace

import netCDF4
import pytest
from research.fire_capacity import adapter, frame, pilot, replay, second, synthetic
from research.fire_capacity.__main__ import write_once
from research.fire_inputs import extract


def sample_week(path, *, tiled=False):
    first = frame.START
    slots = [dict(utc=frame.iso(first + timedelta(minutes=5 * i)), mode=None, sha256=None, key=None) for i in range(2016)]
    name = synthetic.name(first, tiled)
    slots[0].update(key=first.strftime("ABI-L2-FDCC/%Y/%j/%H/") + name, mode="M4" if tiled else "M6", sha256=frame.file_digest(path))
    return dict(week=1, slots=slots)


@pytest.mark.parametrize("tiled", [True, False])
def test_exact_joint_inputs_and_primary(tmp_path, tiled):
    path = tmp_path / "raw"
    synthetic.create(path, frame.START, tiled=tiled)
    week = sample_week(path, tiled=tiled)
    reader = adapter.Reader(week, frame.digest(week))
    assert len(set(reader.expected_units({}))) == 2016
    rows = {key: [] for key in adapter.FIELDS}
    for record in reader.decode(path, {}):
        assert record["unit_ref"] == frame.iso(frame.START)
        rows[record["table"]].append(record["values"])
    bound = frame.digest(rows)
    with netCDF4.Dataset(path) as ds:
        direct = extract(ds)
    assert any(v.startswith("FIRE1") for v in direct.values())
    assert replay.checker_inputs(rows, bound) == direct
    rows["published"][0]["mean_fire_temperature"] = "600.5"
    with pytest.raises(ValueError, match="unbound"):
        replay.checker_inputs(rows, bound)
    path.write_bytes(b"substitution")
    with pytest.raises(ValueError, match="unplanned"):
        list(reader.decode(path, {}))


def test_source_and_gap_validation(tmp_path):
    path = tmp_path / "raw"
    path.write_bytes(b"data")
    week = sample_week(path)
    slot = week["slots"][0]
    stamp, _ = frame.scan_time(slot["key"].split("/")[-1])
    receipt = tmp_path / "receipt"
    source = dict(
        key=slot["key"],
        sha256=slot["sha256"],
        scanStart=stamp.isoformat().replace("+00:00", "Z"),
        interpretationId="fire-interpretation-v2",
        url="https://noaa-goes19.s3.amazonaws.com/" + slot["key"],
    )
    row = dict(
        slot_utc=slot["utc"],
        status="PRESENT",
        receipt=receipt.as_posix(),
        key=slot["key"],
        mode="M6",
        line="1",
        sha256=slot["sha256"],
        expected_sha256=slot["sha256"],
        scan_start=source["scanStart"],
    )
    seen = set()
    assert frame._slot(row, frame.START, receipt, [source], set(), seen) == slot
    for bad in (row, dict(row, status="MISSING"), dict(row, mode="M4"), dict(row, line="0"), dict(row, slot_utc=week["slots"][1]["utc"])):
        with pytest.raises(ValueError):
            frame._slot(bad, frame.START, receipt, [source], set(), seen if bad is row else set())
    with pytest.raises(ValueError, match="identity"):
        adapter.Reader(week, "a" * 64)
    for change in (dict(utc=slot["utc"]), dict(key=slot["key"]), dict(mode="M6"), dict(sha256=slot["sha256"])):
        altered = copy.deepcopy(week)
        altered["slots"][1].update(change)
        with pytest.raises(ValueError):
            frame.validate_week(altered)
    with pytest.raises(ValueError, match="pinned"):
        frame.build_plan(tmp_path, path, "a" * 64, "b" * 64, "c" * 64, weeks_sha256="d" * 64)


def test_second_binds_frame_and_gap_status(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot.shutil, "disk_usage", lambda path: SimpleNamespace(free=100 * pilot.GIB))
    path = tmp_path / "raw"
    synthetic.create(path, frame.START, tiled=False, pattern="empty")
    week = sample_week(path)
    data = tmp_path / "week.json"
    job = tmp_path / "job.json"
    out = tmp_path / "output"
    data.write_bytes(frame.canonical(week))
    monkeypatch.setattr(sys, "argv", ["second.py", str(data), str(job)])
    tables, claims = adapter.declarations()

    def run(sources):
        job.write_bytes(frame.canonical(dict(sources=sources, tables=tables, claims=claims, verdicts=True, output=str(out))))
        second.main()

    source = dict(id="20260901T000000Z", path=str(path), sha256=frame.file_digest(path))
    with pytest.raises(ValueError, match="source count"):
        run([])
    with pytest.raises(ValueError, match="source count"):
        run([source, source])
    run([source])
    records = [frame.parse(line) for line in out.read_bytes().splitlines()]
    words = {k: v for r in records if "verdicts" in r for k, v in r["verdicts"][1].items()}
    assert len(words) == 2016 and words[frame.iso(frame.START)] == "SAT"
    assert list(words.values()).count("UNAVAILABLE") == 2015
    assert {r["rows"][0] for r in records if "rows" in r} == {frame.iso(frame.START)}


def test_incompressible_scan_stops_before_emission(tmp_path):
    path = tmp_path / "noise"
    synthetic.create(path, frame.START, tiled=False, pattern="noise")
    week = sample_week(path)
    with pytest.raises(ValueError, match="claim limit"):
        next(adapter.Reader(week, frame.digest(week)).decode(path, {}))


def test_reserve_and_immutable_output(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot.shutil, "disk_usage", lambda path: SimpleNamespace(free=40 * pilot.GIB))
    with pytest.raises(ValueError, match="reserve"):
        pilot.reserve(tmp_path, 1)
    target = tmp_path / "report"
    write_once(target, {"a": 1})
    with pytest.raises(FileExistsError):
        write_once(target, {"a": 2})
    assert target.read_bytes() == b'{"a":1}'
    with pytest.raises(ValueError, match="duplicate"):
        frame.parse('{"a":1,"a":2}')


@pytest.mark.parametrize("replacement", ["SAT", "UNKNOWN", "UNSAT"])
def test_verify_exact_gap_word(replacement):
    from research.fire_capacity.smoke import check_words

    expected = [("coverage", "observed", "SAT"), ("coverage", "gap", "UNAVAILABLE")]
    check_words(map(frame.canonical, expected), expected)
    with pytest.raises(ValueError, match="gap"):
        check_words(map(frame.canonical, [expected[0], ("coverage", "gap", replacement)]), expected)


def test_pinned_inventory_and_byte_replacement(tmp_path, monkeypatch):
    import csv

    monkeypatch.setattr(frame, "SLOTS", 1)
    manifest = tmp_path / "manifest.csv"
    inventory = tmp_path / "weeks.csv"
    with manifest.open("w") as mf, inventory.open("w") as weekly:
        slots = csv.writer(mf)
        weeks = csv.writer(weekly)
        weeks.writerow(["receipt", "sha256", "slots", "present", "missing"])
        slots.writerow("slot_utc status scan_start mode key local receipt line expected_sha256 sha256 bytes".split())
        for i in range(13):
            first = frame.START + timedelta(weeks=i)
            folder = tmp_path / "titanskies-data" / "goes19" / f"week-{i + 1:02d}-{first.date()}"
            (folder / "files").mkdir(parents=True)
            file = folder / "files" / synthetic.name(first, False)
            file.write_bytes(bytes([i]))
            key = first.strftime("ABI-L2-FDCC/%Y/%j/%H/") + file.name
            sha = frame.file_digest(file)
            start = frame.iso(first + timedelta(seconds=77))
            receipt = folder / "backfill.jsonl"
            receipt.write_bytes(
                frame.canonical(
                    dict(
                        scanStart=start,
                        sha256=sha,
                        key=key,
                        interpretationId="fire-interpretation-v2",
                        url="https://noaa-goes19.s3.amazonaws.com/" + key,
                    )
                )
            )
            relative = receipt.relative_to(tmp_path)
            weeks.writerow([relative, frame.file_digest(receipt), 1, 1, 0])
            slots.writerow([frame.iso(first), "PRESENT", start, "M6", key, file.relative_to(tmp_path), relative, 1, sha, sha, 1])
    pin = frame.file_digest(inventory)

    def build():
        return frame.build_plan(tmp_path, manifest, frame.file_digest(manifest), "b" * 64, "c" * 64, weeks_sha256=pin)

    assert len(build()["weeks"]) == 13
    file.write_bytes(b"X")
    with pytest.raises(ValueError, match="archive file"):
        build()
    receipt.write_bytes(receipt.read_bytes() + b" ")
    with pytest.raises(ValueError, match="receipt identity"):
        build()
    inventory.write_bytes(inventory.read_bytes() + b" ")
    with pytest.raises(ValueError, match="weekly inventory"):
        build()
