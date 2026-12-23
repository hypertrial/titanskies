import csv
import io
import subprocess

import pytest
from research.station.boundary_forecast import derived_humidity, extend, make_pilot, score, verify_timestamp
from research.station.trace_compare import VARS


def test_derived_humidity_and_missing_inputs():
    assert derived_humidity(6250, 7920) == 112000
    assert derived_humidity(None, 7920) is None
    assert derived_humidity(101000, 7920) is None


def test_extend_preserves_missing_values():
    stream = io.StringIO()
    writer = csv.DictWriter(stream, [f"{model}_{v}" for model in ("pred", "own") for v in VARS])
    writer.writeheader()
    writer.writerow({"pred_temperature": 6250, "pred_dew_point_temperature": 7920, "own_temperature": 6250})
    row = next(csv.DictReader(io.StringIO(extend(stream.getvalue().encode()).decode())))
    assert row["pred_derived_relative_humidity"] == "112000"
    assert row["own_derived_relative_humidity"] == ""


def test_score_separates_missing_and_comparable(tmp_path):
    pub = tmp_path / "actual.psv"
    columns = ["DATE", "STATION"] + [v + suffix for v in VARS for suffix in ("", "_Source_Code", "_Report_Type", "_Source_Station_ID")]
    with pub.open("w", newline="") as f:
        writer = csv.DictWriter(f, columns, delimiter="|")
        writer.writeheader()
        writer.writerow(
            {
                "DATE": "2026-12-17T00:00:00",
                "STATION": "BEM00006414",
                "temperature": "6.25",
                "temperature_Source_Code": "412",
                "temperature_Report_Type": "FM94_1",
                "temperature_Source_Station_ID": "WMO-06414",
            }
        )

    def forecast(stamp, sid, temp):
        return {
            "stamp": stamp,
            "sid": sid,
            **{f"{m}_{v}": temp if v == "temperature" else None for m in ("pred", "own") for v in [*VARS, "derived_relative_humidity"]},
        }

    result = score(
        [forecast("202612170000", 6414, 6250), forecast("202612170100", 6414, None), forecast("202612210000", 6414, 0)],
        pub,
        "202612170000",
        "202612180000",
    )
    t = next(x for x in result["scores"] if x["hypothesis"] == "pred" and x["variable"] == "temperature")
    assert (t["slots"], t["comparable"], t["equal"], t["both_missing"], t["publication_row_missing"]) == (2, 1, 1, 1, 1)
    assert result["forecast_rows_outside_interval"] == 1


def test_rejects_modified_frozen_artifact(tmp_path):
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "manifest.json").write_text('{"sha256":{"0000.json":"incorrect"}}')
    (batch / "0000.json").write_text("{}")
    with pytest.raises(ValueError, match="mismatch"):
        make_pilot(batch, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_timestamp_failure_never_passes(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        verify_timestamp(tmp_path / "forecast", tmp_path / "response", tmp_path / "ca")


@pytest.mark.parametrize("kind", ["empty", "wrong_header", "header_only", "unrelated", "short_row"])
def test_unscorable_publication_never_earns_absence_credit(tmp_path, kind):
    pub = tmp_path / "panel.psv"
    columns = ["DATE", "STATION"] + [v + suffix for v in VARS for suffix in ("", "_Source_Code", "_Report_Type", "_Source_Station_ID")]
    with pub.open("w", newline="") as f:
        writer = csv.DictWriter(f, columns, delimiter="|")
        if kind == "wrong_header":
            f.write("DATE|STATION\n")
        elif kind != "empty":
            writer.writeheader()
            if kind == "unrelated":
                writer.writerow({"DATE": "2026-12-16T00:00:00", "STATION": "BEM00006414"})
            elif kind == "short_row":
                f.write("2026-12-17T00:00:00|BEM00006414\n")
    with pytest.raises(ValueError, match="publication"):
        score([{"stamp": "202612170000", "sid": 6414}], pub, "202612170000", "202612180000")
