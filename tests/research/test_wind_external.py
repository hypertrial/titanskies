import datetime as dt
from pathlib import Path

import numpy as np
from research.wind_audit import external


def test_missing_external_data_is_explicit(tmp_path: Path) -> None:
    def no_network(url: str, limit: int) -> bytes:
        raise OSError("offline")

    result = external.prepare(tmp_path, no_network)
    assert len(result["unavailable"]) == 7
    assert not result["available"]
    arrays = {key: np.array([0.0]) for key in ("lat", "lon", "pressure", "time", "wind_speed", "wind_direction", "DQF")}
    assert external.analyze(tmp_path, "example", arrays)["status"] == "unavailable"


def test_distance_and_track_strata(tmp_path: Path) -> None:
    assert external._distance(np.array([0.0]), np.array([0.0]), 0, 0)[0] == 0
    directory = tmp_path / "external"
    directory.mkdir()
    (directory / "hurdat.txt").write_text(
        "AL092024, HELENE, 2,\n20240926, 1200, , HU, 30.0N, 85.0W, 80,\n20240926, 1800, , HU, 30.0N, 85.0W, 80,\n"
    )
    stamp = dt.datetime(2024, 9, 26, 12, tzinfo=dt.UTC).timestamp() - 946728000
    arrays = dict(
        lat=np.array([30.0]),
        lon=np.array([-85.0]),
        pressure=np.array([500.0]),
        time=np.array([stamp]),
        wind_speed=np.array([10.0]),
        wind_direction=np.array([0.0]),
        DQF=np.array([0.0]),
    )
    assert external.analyze(tmp_path, "sample", arrays)["storm_strata_track_point_counts"]["within_300_km"] == 1


def test_igra_columns_and_removed_values(tmp_path: Path) -> None:
    import zipfile

    directory = tmp_path / "external"
    directory.mkdir()
    header = "#USM00072201 2024 09 26 12 1200    2                                      \n"

    def level(direction: int, speed: int) -> str:
        row = list(" " * 51)
        row[9:15] = f"{50000:6d}"
        row[40:45] = f"{direction:5d}"
        row[46:51] = f"{speed:5d}"
        return "".join(row) + "\n"

    with zipfile.ZipFile(directory / "USM00072201.zip", "w") as archive:
        archive.writestr("station.txt", header + level(270, 125) + level(-8888, 100))
    rows = external._read_soundings(tmp_path)
    assert len(rows) == 1
    assert tuple(rows[0][3:6]) == (500.0, 270.0, 12.5)
    assert rows[0][6] == 0


def test_import_digest_and_lineage(tmp_path: Path) -> None:
    import hashlib
    import json

    import pytest

    source = tmp_path / "source.bufr"
    source.write_bytes(b"BUFRsynthetic")
    manifest = tmp_path / "manifest.json"
    data = {
        "type": "bufr",
        "observation": "OR_ABI-L2-DMWF-M6C02_G18_s20242760000000_e20242760010000_c20242760011000.nc",
        "source_url": "https://example.com/source",
        "path": source.name,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    manifest.write_text(json.dumps(data))
    result = external.import_evidence(tmp_path, manifest)
    assert "not independently established" in result["lineage"]
    source.write_bytes(b"BUFRmodified")
    with pytest.raises(ValueError, match="digest mismatch"):
        external.import_evidence(tmp_path, manifest)


def test_header_coordinates_and_paired_metrics(tmp_path: Path) -> None:
    from research.wind_audit.external import _parse_station

    header = list(" " * 71)
    header[0:12] = "#USM00072201"
    header[13:17], header[18:20], header[21:23], header[24:26] = "2024", "09", "26", "12"
    header[27:31] = "1200"
    header[55:62], header[63:71] = f"{300000:7d}", f"{-850000:8d}"
    level = list(" " * 51)
    level[3:8] = f"{0:5d}"
    level[9:15], level[40:45], level[46:51] = f"{50000:6d}", f"{350:5d}", f"{100:5d}"
    rows = _parse_station(["".join(header), "".join(level)], 0, 0)
    assert rows[0][1:3] == (30, -85)
    directory = tmp_path / "external"
    directory.mkdir()
    unresolved = list(rows[0])
    unresolved[6] = 0.0
    np.save(directory / "soundings-index.npy", np.asarray([rows[0], unresolved]))
    stamp = dt.datetime(2024, 9, 26, 12, tzinfo=dt.UTC).timestamp() - 946728000
    arrays = {
        "lat": np.array([30.0]),
        "lon": np.array([-85.0]),
        "pressure": np.array([500.0]),
        "time": np.array([stamp]),
        "wind_speed": np.array([12.0]),
        "wind_direction": np.array([10.0]),
        "DQF": np.array([0.0]),
    }
    analysis = external.analyze(tmp_path, "test", arrays)
    assert analysis["time_unresolved_nearby"] == 1
    result = analysis["comparisons"]
    assert result["all"]["primary"]["count"] == 1
    assert result["all"]["primary"]["mean_speed_bias_m_s"] == 2
    assert result["all"]["primary"]["mean_absolute_direction_error_degrees"] == 20
    assert result["all"]["primary"]["matches"][0]["match_id"] == result["first"]["primary"]["matches"][0]["match_id"]
