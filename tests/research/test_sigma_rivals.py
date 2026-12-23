import pytest
from research.station.sigma_rivals import predictions


def test_variable_width_and_missingness_rivals():
    rows = [
        [20, "t", None, [[27315, 1, 2, 3], [None, 4, 5, 6]]],
        [10, "t", None, [[27325, 7, 8, 9]]],
        [30, "t", None, [[27335, 10, 11, 12], [27345, 13, 14, 15]]],
        [40, "t", None, [[27355, 16, 17, 18]]],
    ]
    p = predictions(rows, 2)
    assert p["flat"] == (100, 700, 8000)
    assert p["fixed2"] == (100, 700, 8000)
    assert p["own"] == (200, 1000, 11000)
    assert p["sorted_flat"] == (None, 400, 5000)
    assert p["compact_complete"] == (200, 1000, 11000)
    assert p["next_flat"] == (200, 1000, 11000)
    assert predictions(rows, 3)["fixed2"] is None


def test_symmetric_missingness_and_field_compaction():
    from research.station.sigma_rivals import symmetric_score

    rows = [[1, "t", None, [[None, 1, 2, 3], [27315, None, 4, 5]]], [2, "t", None, [[27325, 6, 7, 8]]]]
    p = predictions(rows, 1)
    assert p["compact_field"] == (100, 600, 4000)
    assert p["primary_only"] == (100, 600, 7000)
    assert p["previous_flat"] == (None, 100, 2000)
    scores = symmetric_score(p, (100, 600, None))
    assert scores["flat"] == ["different", "prediction_missing", "observation_missing"]
    assert scores["compact_field"] == ["match", "match", "observation_missing"]
    assert scores["primary_only"] == ["match", "match", "observation_missing"]


def test_incomplete_flat_does_not_exclude_a_rival(monkeypatch, tmp_path):
    import csv

    from research.station import sigma_rivals

    rows = [[1, "t", None, [[27315, 1, 2, 3], [None, 4, 5, 6]]], [2, "t", None, [[27325, 7, 8, 9]]]]
    monkeypatch.setattr(sigma_rivals, "load_frames", lambda root: ([], {"hash": {"rows": rows, "header": "ISAA00 TEST 010000"}}))
    path = tmp_path / "cases.csv"
    row = {
        "ed": "18",
        "stamp": "t",
        "sha": "hash",
        "pos": "2",
        "sid": "2",
        "outcome": "incomplete_input",
        "pred": "(None, 400, 5000, 600)",
        "obs": "(100, 700, 8000, 900)",
        "header": "ISAA00 TEST 010000",
        "country": "AA",
    }
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="incomplete case inventory"):
        sigma_rivals.compare(tmp_path, path)
    with path.open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row)
        for ed in ("18", "21"):
            writer.writerow(dict(row, ed=ed, pos="1", sid="1", outcome="absent"))
        writer.writerow(dict(row, ed="21", outcome="absent"))
    *_, symmetric, pairs = sigma_rivals.compare(tmp_path, path)
    assert symmetric["all", "all", "flat", "tuple"]["prediction_missing"] == 1
    assert symmetric["all", "all", "own", "tuple"]["match"] == 1
    assert pairs["own", "tuple"]["prediction_missing/match"] == 1

    original = path.read_text()
    path.write_text(original.replace("incomplete_input", "typo"))
    with pytest.raises(ValueError, match="unrecognized case outcome"):
        sigma_rivals.compare(tmp_path, path)
    path.write_text(original)
    with path.open("a", newline="") as stream:
        csv.DictWriter(stream, fieldnames=row).writerow(dict(row, pos="02"))
    with pytest.raises(ValueError, match="duplicate"):
        sigma_rivals.compare(tmp_path, path)


def test_manifest_inventory(tmp_path):
    import hashlib

    from research.station.sigma_rivals import load_frames
    from research.station.sigma_world import snapshot_manifest

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    manifest = tmp_path / "manifest.sha256"
    name = "2026120100.bufr"
    line = f"{hashlib.sha256(b'bytes').hexdigest()}  {name}\n"
    manifest.write_text(line)
    with pytest.raises(ValueError, match="input set"):
        snapshot_manifest(tmp_path)
    (inputs / name).write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        load_frames(tmp_path)
    for entry in ("", line + line, line.replace(name, "../" + name)):
        manifest.write_text(entry)
        with pytest.raises(ValueError):
            snapshot_manifest(tmp_path)
