"""Synthetic retained-location binding and iterator boundary regressions."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("archive_replay", Path(__file__).with_name("bettong_archive_replay.py"))
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


@pytest.fixture
def rows():
    return [
        ("20260902", "00", 0, 1, 1, "12345", "202609020001"),
        ("20260902", "00", 0, 2, 2, "12345", "202609020001"),
        ("20260902", "06", 7, 1, 3, "23456", "202609020600"),
        ("20260902", "18", 2, 1, 4, "34567", "202609021800"),
    ]


def expected(rows):
    payload = b"".join(("|".join(map(str, row)) + "\n").encode("ascii") for row in rows)
    return hashlib.sha256(payload).hexdigest()


def test_exact_digest_and_no_consumption_of_next_day(rows):
    next_day = ("20260903", "00", 0, 1, 1, "99999", "202609030000")
    stream = iter([*rows, next_day])
    assert archive.location_digest(stream, "20260902", len(rows)) == expected(rows)
    assert next(stream) == next_day
    with pytest.raises(StopIteration):
        next(stream)


def test_short_iterator_is_rejected(rows):
    with pytest.raises((ValueError, StopIteration)):
        archive.location_digest(iter(rows[:-1]), "20260902", len(rows))


@pytest.mark.parametrize(
    "mutation", ["wrong_day", "ordinal_zero", "ordinal_gap", "cycle_decrease", "duplicate_position", "subset_decrease", "offset_decrease"]
)
def test_wrong_day_ordinal_and_location_order_refused(rows, mutation):
    changed = list(rows)
    if mutation == "wrong_day":
        changed[1] = ("20260903", *changed[1][1:])
    elif mutation == "ordinal_zero":
        changed[0] = (*changed[0][:4], 0, *changed[0][5:])
    elif mutation == "ordinal_gap":
        changed[1] = (*changed[1][:4], 3, *changed[1][5:])
    elif mutation == "cycle_decrease":
        changed[3] = (changed[3][0], "00", *changed[3][2:])
    elif mutation == "duplicate_position":
        changed[1] = (*changed[0][:4], 2, *changed[1][5:])
    elif mutation == "subset_decrease":
        changed[1] = (*changed[1][:3], 0, *changed[1][4:])
    else:
        changed[1] = (changed[1][0], "00", 0, 2, *changed[1][4:])
        changed[0] = (changed[0][0], "00", 1, 1, *changed[0][4:])
    with pytest.raises(ValueError):
        archive.location_digest(iter(changed), "20260902", len(changed))


def test_known_missing_cycle_does_not_permit_18_utc():
    rows = [("20260901", "00", 0, 1, 1, "12345", "202609010000"), ("20260901", "18", 0, 1, 2, "12345", "202609011800")]
    with pytest.raises(ValueError):
        archive.location_digest(iter(rows), "20260901", 2)


def test_valid_previous_cycle_on_exception_day():
    rows = [("20260901", "12", 8, 1, 1, "12345", "202609011200")]
    assert archive.location_digest(iter(rows), "20260901", 1) == expected(rows)


def test_legacy_locator_requires_exact_authorized_source(tmp_path):
    root, other = tmp_path / "study", tmp_path / "archive"
    root.mkdir()
    other.mkdir()
    filename = "20260401.tar.gz"
    actual = other / filename
    actual.write_bytes(b"fixture")
    locator = root / filename
    locator.symlink_to("../archive/" + filename)
    assert archive.archive_path(root, filename, [other]) == actual
    for allowed in ([], [other, other], [tmp_path]):
        with pytest.raises(ValueError):
            archive.archive_path(root, filename, allowed)
    actual.unlink()
    actual.symlink_to("../study/" + filename)
    with pytest.raises(ValueError):
        archive.archive_path(root, filename, [other])


@pytest.mark.parametrize("target", ["../archive/20260402.tar.gz", "../archive/./20260401.tar.gz", "../archive/x/../20260401.tar.gz"])
def test_locator_aliases_are_rejected(tmp_path, target):
    root, other = tmp_path / "study", tmp_path / "archive"
    root.mkdir()
    other.mkdir()
    filename = "20260401.tar.gz"
    (other / filename).write_bytes(b"fixture")
    (root / filename).symlink_to(target)
    with pytest.raises(ValueError):
        archive.archive_path(root, filename, [other])


@pytest.mark.parametrize("fault", ["none", "missing_receipt", "wrong_receipt", "changed_table"])
def test_replay_dual_mode_requires_pinned_table_for_each_day(tmp_path, monkeypatch, fault):
    import sys
    import time
    from types import SimpleNamespace

    row = ("20260902", "00", 0, 1, 1, "12345", "202609020001")
    locations = tmp_path / "locations"
    locations.write_bytes(b"location fixture")
    table = tmp_path / "table"
    table.write_bytes(b"synthetic dictionary")
    pin = hashlib.sha256(table.read_bytes()).hexdigest()
    coords = SimpleNamespace(
        LOCATIONS=hashlib.sha256(locations.read_bytes()).hexdigest(), INVENTORY="a" * 64, locations=lambda stream: (x for x in [row])
    )
    monkeypatch.setitem(sys.modules, "bettong_coordinates", coords)
    monkeypatch.setitem(sys.modules, "bettong_adpsfc", SimpleNamespace(TABLE_SHA=pin))
    info = {
        "day": "20260902",
        "archive": "a",
        "weather": "b",
        "cycles": {},
        "mask_counts": {},
        "valid": 1,
        "excluded": 0,
        "occurrence_sha256": "c",
        "exception": None,
    }
    loc_pin = expected([row])
    submitted = []

    def decoder(*args, **kwargs):
        submitted.append(kwargs.get("second_table"))
        result = {**info, "location_sha256": loc_pin}
        if fault != "missing_receipt":
            result["second_table_sha256"] = "0" * 64 if fault == "wrong_receipt" else pin
        if fault == "changed_table":
            table.write_bytes(b"different dictionary")
        return result

    def digest(path, deadline):
        raw = path.read_bytes()
        st = path.stat()
        return hashlib.sha256(raw).hexdigest(), (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)

    monkeypatch.setitem(sys.modules, "bettong_archive_day", SimpleNamespace(decode_day=decoder, _digest=digest))
    monkeypatch.setitem(
        sys.modules,
        "bettong_candidate_audit",
        SimpleNamespace(_open=lambda path: (path.open("rb"), (0, 0, path.stat().st_size)), _stable=lambda *args: None),
    )
    monkeypatch.setattr(archive, "_load", lambda *args: ([{"file": "one"}], [info], "id", "binding"))
    monkeypatch.setattr(archive, "archive_path", lambda *args: tmp_path / "archive")

    class Pool:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def submit(self, function, *args, **kwargs):
            result = function(*args, **kwargs)
            from concurrent.futures import Future

            job = Future()
            job.set_result(result)
            return job

    monkeypatch.setattr(archive, "ProcessPoolExecutor", Pool)
    args = (tmp_path / "inventory", tmp_path / "reference", locations, tmp_path, tmp_path, tmp_path, tmp_path, 1, True)
    log = tmp_path / "day-log.jsonl"
    if fault == "none":
        result = archive.replay(*args, second_table=table, deadline=time.monotonic() + 10, day_log=log)
        assert result["second_table_sha256"] == pin
        assert result["days"][0]["second_table_sha256"] == pin
        assert log.read_bytes() == (json.dumps(result["days"][0], sort_keys=True, allow_nan=False) + "\n").encode()
        original = log.read_bytes()
        with pytest.raises(FileExistsError):
            archive.replay(*args, second_table=table, deadline=time.monotonic() + 10, day_log=log)
        assert log.read_bytes() == original
    else:
        with pytest.raises((ValueError, KeyError, OSError)):
            archive.replay(*args, second_table=table, deadline=time.monotonic() + 10, day_log=log)
        if fault in ("missing_receipt", "wrong_receipt"):
            assert log.read_bytes() == b""
    assert submitted == [table]


def test_dual_mode_rejects_unpinned_table_before_decoder(tmp_path, monkeypatch):
    import sys
    import time
    from types import SimpleNamespace

    table = tmp_path / "table"
    table.write_bytes(b"wrong")
    monkeypatch.setitem(sys.modules, "bettong_coordinates", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "bettong_adpsfc", SimpleNamespace(TABLE_SHA="0" * 64))
    monkeypatch.setitem(
        sys.modules,
        "bettong_archive_day",
        SimpleNamespace(
            decode_day=lambda *args, **kwargs: pytest.fail("decoder must not start"),
            _digest=lambda path, deadline: (hashlib.sha256(path.read_bytes()).hexdigest(), ()),
        ),
    )
    monkeypatch.setitem(sys.modules, "bettong_candidate_audit", SimpleNamespace(_open=None, _stable=None))
    args = (tmp_path, tmp_path, tmp_path, tmp_path, tmp_path, tmp_path, tmp_path, 1, True)
    with pytest.raises(ValueError):
        archive.replay(*args, second_table=table, deadline=time.monotonic() + 10)


def test_ordered_days_bounded_completion_and_canonical_reduction():
    import time
    from concurrent.futures import Future

    submitted = []
    accepted = []

    def submit(i):
        assert len(submitted) - len(accepted) < 4
        job = Future()
        submitted.append(job)
        if i:
            job.set_result(i)
        if i == 3:
            submitted[0].set_result(0)
        return job

    archive._ordered_days(12, 2, submit, lambda i, v: accepted.append((i, v)), time.monotonic() + 2)
    assert accepted == [(i, i) for i in range(12)]


def test_later_failure_cancels_stalled_first_day():
    import time
    from concurrent.futures import Future

    first, second = Future(), Future()
    second.set_exception(ValueError("failed later day"))
    with pytest.raises(ValueError, match="failed later day"):
        archive._ordered_days(5, 2, lambda i: (first, second)[i], lambda *_: pytest.fail("accepted"), time.monotonic() + 2)
    assert first.cancelled()


def test_cancel_before_dispatch_issues_no_worker():
    import time
    from concurrent.futures import CancelledError
    from threading import Event

    stop = Event()
    stop.set()
    with pytest.raises(CancelledError):
        archive._ordered_days(1, 1, lambda i: pytest.fail("issued"), lambda *_: pytest.fail("accepted"), time.monotonic() + 2, cancel=stop)


def test_cancel_pending_day_prevents_reduction():
    import time
    from concurrent.futures import CancelledError, Future
    from threading import Event

    stop = Event()
    job = Future()

    def submit(i):
        stop.set()
        return job

    with pytest.raises(CancelledError):
        archive._ordered_days(2, 1, submit, lambda *_: pytest.fail("accepted"), time.monotonic() + 2, cancel=stop)
    assert job.cancelled()
