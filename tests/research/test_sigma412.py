"""Mutation and ambiguity checks for the fixed Latvia experiment."""

import subprocess
from pathlib import Path

import pytest
from research.station.sigma_predictions import classify, predict
from research.station.sigma_raw import IDS

BIN = Path("lean/.lake/build/bin/sigma_412")


def test_history(tmp_path):
    p = tmp_path / "rows"
    row = "2 26229 26422 70 27475 27925 0 0 6100 1800 1021300 18 10213 27925" + " 27475" * 25
    p.write_text(row + "\n")
    assert subprocess.check_output([BIN, "history", p], text=True).strip() == "#[1, 1, 1, 0, 0, 0, 0, 1]"
    for bad in (row.replace("26422", "26406"), row[:-6], row.replace("27925", "27926"), row.replace("0 0 6100", "0 1 6100")):
        p.write_text(bad)
        assert subprocess.run([BIN, "history", p]).returncode


def test_forecast(tmp_path):
    p = tmp_path / "rows"
    rows = [f"0 20 1 0 {i + 1} {sid} 27725 36 164 10051 90 {27317 + i} 6 4 0 0" for i, sid in enumerate(IDS)]
    p.write_text("\n".join(rows))
    results = list(predict(p))
    assert len(results) == 13
    for r in results:
        j = IDS.index(r["target"]) // 2
        assert r["donor"] == IDS[j]
        assert r["options"][0][0] == (20 + j * 10, 600, 4000)
    p.write_text("\n".join(rows[:-1]))
    with pytest.raises(ValueError, match="incomplete"):
        list(predict(p))


def test_alternatives():
    a, b, c = (20, 600, 4000), (4100, 3600, 164000), (3600, 3300, 151000)
    assert classify([(a, b, c)], a) == "statistic_vs_two_primaries"
    assert classify([(a, b, c)], c) == "named_primary"
    assert classify([(a, b, c)], b) == "donor_primary"
    assert classify([(a, a, c)], a) == "tie"
    assert classify([(a, b, c), (a, c, b)], a) == "version_conflict"
    assert classify([(a, b, c)], (20, None, 4000)) == "incomplete"


def test_collision_outside_donor_half(tmp_path):
    import hashlib

    from research.station.sigma_predictions import alternatives

    (tmp_path / "raw").mkdir()
    path = tmp_path / "raw/lean.txt"
    path.write_text("0 20 1 0 1 26422 27725 36 164 10051 90 27317 6 4 0 0\n0 20 1 0 26 26447 27725 36 164 10051 90 27317 6 4 0 0\n")
    (tmp_path / "forecast.sha256").write_text("\n\n" + hashlib.sha256(path.read_bytes()).hexdigest())
    index = alternatives(tmp_path)
    assert index["2026-12-20T01:00:00", (20, 600, 4000), "statistic"] == {26422, 26447}
    path.write_text("")
    with pytest.raises(ValueError, match="changed decoder"):
        alternatives(tmp_path)
