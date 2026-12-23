import csv
import json

import pytest
from research.station.boundary_order import predict
from research.station.sigma_blind import FIELDS, freeze, make_forecasts, score
from research.station.trace_compare import VARS


def frame():
    rows = [
        dict(sid=sid, stamp="202612231400", cells=[[v, v + 1] for v in (28000, 20, 10000, 100, 50, 10000, 27000, 1)])
        for sid in (12345, 12346)
    ]
    rows[1]["cells"][1][0] = 30
    return dict(status="decoded", n=2, rows=rows, predictions=predict(rows))


def fixture(path, frames):
    path.write_text(json.dumps({"frames": frames}) + "\n")


def published(path, *, value="2", flag="", sid="12346"):
    fields = ["STATION", "DATE"] + [
        k + suffix
        for k in VARS
        for suffix in ("", "_Source_Code", "_Report_Type", "_Source_Station_ID", "_Measurement_Code", "_Quality_Code")
    ]
    row = {
        "STATION": "TEST",
        "DATE": "2026-12-23T14:00:00",
        "wind_speed": value,
        "wind_speed_Source_Code": "412",
        "wind_speed_Report_Type": "FM94_1",
        "wind_speed_Source_Station_ID": "WMO-" + sid,
        "wind_speed_Quality_Code": flag,
    }
    with path.open("w") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter="|")
        w.writeheader()
        w.writerow(row)


def test_frozen_models_and_missingness(tmp_path):
    source = tmp_path / "ordered.jsonl"
    fixture(source, [frame()])
    frozen = tmp_path / "frozen.json"
    commitment = freeze(source, frozen)
    wind = next(r for r in json.loads(frozen.read_bytes())["rows"] if r["sid"] == 12346 and r["variable"] == "wind_speed")
    assert wind["variants"] == [[12345, 2, 2100, 3000, 2000]]
    folder = tmp_path / "publication"
    folder.mkdir()
    published(folder / "one.psv")
    output = tmp_path / "score.json"
    score(frozen, commitment, folder, output)
    counts = {(x["variable"], x["group"], x["status"]): x["count"] for x in json.loads(output.read_bytes())["counts"]}
    assert counts["wind_speed", "donor_primary", "equal"] == 1
    assert counts["wind_speed", "shifted", "different"] == 1
    assert counts["temperature", "observation", "other_or_unidentified_source"] == 1
    assert counts["wind_speed", "observation", "no_identified_row"] == 1
    with pytest.raises(ValueError, match="digest mismatch"):
        score(frozen, "0" * 64, folder, tmp_path / "bad.json")
    with pytest.raises(FileExistsError):
        freeze(source, frozen)


def test_conflicts_and_duplicate_publications(tmp_path):
    a, b = frame(), frame()
    b["rows"][0]["cells"][1][1] = None
    b["predictions"] = predict(b["rows"])
    source = tmp_path / "ordered.jsonl"
    fixture(source, [a, b])
    rows, counts = make_forecasts(source.read_bytes())
    wind = next(r for r in rows if r["sid"] == 12346 and r["variable"] == "wind_speed")
    assert len(wind["variants"]) == 2
    assert counts["conflicting_slots"] == 1
    frozen = tmp_path / "freeze.json"
    commitment = freeze(source, frozen)
    folder = tmp_path / "pub"
    folder.mkdir()
    published(folder / "a.psv", flag="X")
    published(folder / "b.psv")
    out = tmp_path / "scores.json"
    score(frozen, commitment, folder, out)
    result = next(r for r in json.loads(out.read_bytes())["rows"] if r["sid"] == 12346 and r["variable"] == "wind_speed")
    assert result["observation_status"] == "ambiguous_rows"
    assert result["forecast_status"] == "conflict"


def test_hourly_filter_and_fields():
    a = frame()
    for r in a["rows"]:
        r["stamp"] = "202612231401"
    with pytest.raises(ValueError, match="no eligible"):
        make_forecasts((json.dumps({"frames": [a]}) + "\n").encode())
    assert len(FIELDS) == len(VARS)


def test_observation_statuses(tmp_path):
    from research.station.sigma_blind import load_publications, observation

    p = tmp_path / "one.psv"
    key = ("202612231400", 12346)
    published(p, value="", flag="X")
    index, _ = load_publications(tmp_path, {key})
    assert observation(index[key], 12346, "wind_speed") == ("flagged", None)
    published(p, value="")
    index, _ = load_publications(tmp_path, {key})
    assert observation(index[key], 12346, "wind_speed") == ("missing", None)
    published(p, value="2.0001")
    index, _ = load_publications(tmp_path, {key})
    assert observation(index[key], 12346, "wind_speed") == ("invalid_value", None)


def test_mixed_width_and_unattributed_blank(tmp_path):
    from research.station.sigma_blind import load_publications, observation

    a = frame()
    a["rows"][1]["cells"][1].pop()
    a["predictions"] = predict(a["rows"])
    rows, _ = make_forecasts(json.dumps({"frames": [a]}).encode())
    assert next(r for r in rows if r["sid"] == 12346 and r["variable"] == "wind_speed")["variants"] == [[12345, 2, 2100, 3000, 2000]]
    p = tmp_path / "mixed.psv"
    published(p)
    with p.open() as f:
        row = next(csv.DictReader(f, delimiter="|"))
    row["relative_humidity_Source_Station_ID"] = "WMO-12345"
    with p.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=row, delimiter="|")
        writer.writeheader()
        writer.writerow(row)
    for sid in (12345, 12346):
        key = ("202612231400", sid)
        index, _ = load_publications(tmp_path, {key})
        assert observation(index[key], sid, "temperature") == ("other_or_unidentified_source", None)


def test_unrelated_end_of_day_is_excluded(tmp_path):
    from collections import Counter

    from research.station.sigma_blind import load_publications

    p = tmp_path / "test.psv"
    published(p)
    with p.open("a") as f:
        f.write(p.read_text().splitlines()[1].replace("14:00:00", "24:00:00") + "\n")
    key = ("202612231400", 12346)
    excluded = Counter()
    index, _ = load_publications(tmp_path, {key}, excluded)
    assert len(index[key]) == 1
    assert excluded == {"hour_24": 1}
