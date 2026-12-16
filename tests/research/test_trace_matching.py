import numpy as np
from research.wind_trace.assimilation import classify
from research.wind_trace.match import false_match_upper, match_vectors, timing


def vector(lat, lon, pressure, speed, direction, time):
    return dict(
        zip(
            ("lat", "lon", "pressure", "speed", "direction", "time"),
            (np.array(x, dtype=float) for x in (lat, lon, pressure, speed, direction, time)),
            strict=False,
        )
    )


def test_time_is_not_compared_to_midpoint_during_matching():
    a = vector([10], [179.999], [800], [10], [359.9], [1000])
    b = vector([10], [-180.001], [800], [10], [-0.1], [1285])
    assert match_vectors(a, b) == [dict(primary_index=0, other_index=0)]
    assert timing(1285, 1000, 1570) == "midpoint"


def test_duplicate_candidates_are_ambiguous_in_both_directions():
    a = vector([10, 10], [20, 20], [800, 800], [10, 10], [90, 90], [1000, 1000])
    b = vector([10], [20], [800], [10], [90], [1000])
    assert not match_vectors(a, b)
    assert not match_vectors(b, a)


def test_controls_and_final_usage_gate():
    assert false_match_upper(0, 0) is None
    assert false_match_upper(0, 3000) < 0.001
    base = dict(identity_verified=True, diagnostic_hash_verified=True, state="assimilated")
    assert classify(base) == "unresolved"
    assert classify(dict(base, diagnostic_stage="final_analysis", effective_weight=1)) == "assimilated"
    assert classify(dict(base, diagnostic_stage="final_analysis", effective_weight=0)) == "unresolved"
    assert timing(1001, 1000, 1005) == "ambiguous"


def test_speed_anomaly_matching_omits_speed():
    a = vector([10], [20], [800], [22], [90], [1000])
    b = vector([10], [20], [800], [21], [90], [1000])
    assert not match_vectors(a, b)
    assert match_vectors(a, b, omit="speed") == [dict(primary_index=0, other_index=0)]


def test_diagnostic_import_checks_hash_and_never_promotes_unvalidated_format(tmp_path):
    import hashlib
    import json

    import netCDF4
    from research.wind_trace.assimilation import run

    raw = tmp_path / "sample.nc"
    with netCDF4.Dataset(raw, "w") as f:
        f.createDimension("n", 1)
        f.createVariable("Observation", "f4", ("n",))[:] = [1]
    digest = hashlib.sha256(raw.read_bytes()).hexdigest()
    folder = tmp_path / "imports" / digest
    folder.mkdir(parents=True)
    raw.rename(folder / "input")
    (folder / "receipt.json").write_text(
        json.dumps(
            {
                "type": "diag",
                "sha256": digest,
                "source_url": "https://nomads.ncep.noaa.gov/sample.nc",
                "system": "gdas",
                "day": "2026-12-15",
                "hour": 0,
            }
        )
    )
    result = run(tmp_path)
    assert result["status"] == "unresolved"
    assert result["records"][0]["variables"] == ["Observation"]
    with (folder / "input").open("ab") as f:
        f.write(b"tampered")
    assert "hash mismatch" in run(tmp_path)["records"][0]["reason"]


def test_actual_descriptor_precision_prevents_coarse_false_match():
    a = vector([10], [20], [800], [22], [90], [1000])
    b = vector([10.001], [20], [800], [22], [90], [1000])
    b["resolution"] = np.array([[0.00001, 0.00001, 0.1, 0.1, 1]])
    assert not match_vectors(a, b)
    b["lat"][0] = 10.000004
    assert match_vectors(a, b) == [dict(primary_index=0, other_index=0)]


def test_real_file_match_outputs_compact_evidence_and_control_gate(tmp_path):
    import hashlib
    import json

    import duckdb
    import netCDF4
    from research.wind_trace.match import run

    path = tmp_path / "OR_ABI-L2-DMWF-M6C14_G18_s20263490200214_e20263490209523_c20263490226294.nc"
    start = 850000000.0
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("vector", 1)
        f.createDimension("bounds", 2)
        for key, value in (("lat", 10), ("lon", 20), ("pressure", 800), ("wind_speed", 22), ("wind_direction", 90)):
            f.createVariable(key, "f8", ("vector",))[:] = [value]
        f.createVariable("time", "f8", ("vector",))[:] = [start]
        f.createVariable("DQF", "i1", ("vector",))[:] = [0]
        f.createVariable("time_bounds", "f8", ("bounds",))[:] = [start, start + 570]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    root = tmp_path / "study"
    (root / "decoded").mkdir(parents=True)
    source = tmp_path / "bufr"
    source.write_bytes(b"placeholder")
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    out = root / "decoded" / f"{sha}.parquet"
    con = duckdb.connect()
    con.execute(
        """copy (select 'G18' satellite, 14 band, 10.0 lat, 20.0 lon, 800.0 pressure,
        22.0 speed, 90.0 direction, ?::double time, 1 message, 2 subset,
        .00001 lat_resolution, .00001 lon_resolution, .1 pressure_resolution,
        .1 speed_resolution, 1.0 direction_resolution, 1.0 time_resolution)
        to ? (format parquet)""",
        [start + 946728000, str(out)],
    )
    con.close()
    import datetime as dt

    day = dt.datetime.fromtimestamp(start + 946728000, dt.UTC).date().isoformat()
    result = run(
        root,
        [dict(name=path.name, path=str(path), sha=digest, role="fresh")],
        [dict(path=str(source), sha=sha, day=day, hour=0, system="rap", stream="satwnd")],
    )
    assert result["matched"] == 1
    summary = json.loads(next((root / "matches").glob(f"{digest}-*.json")).read_text())
    assert summary["records"][0]["time_class"] == "start"
    assert summary["negative_control"]["eligible_for_promotion"] is False
    assert (root / "matches" / summary["record_file"]).exists()


def test_candidate_touching_another_ambiguous_record_is_rejected():
    a = vector([10, 10.009], [20, 20], [800, 800], [22, 22], [90, 90], [1000, 1000])
    b = vector([10, 10.0045], [20, 20], [800, 800], [22, 22], [90, 90], [1000, 1000])
    assert not match_vectors(a, b)
