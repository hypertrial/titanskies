import datetime as dt
import hashlib

import netCDF4
from research.wind_trace.experiment_inputs import wind_rows


def test_scan_deduplicated_and_midpoint_window_included(tmp_path):
    cycle = dt.datetime(2026, 12, 15, 6, tzinfo=dt.UTC).timestamp()
    path = tmp_path / "OR_ABI-L2-DMWF-M6C14_G18_s20263490600000_e20263490609523_c20263490559000.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("v", 1)
        f.createDimension("b", 2)
        for name, val in [("lat", 35), ("lon", -110), ("pressure", 500), ("wind_speed", 20), ("wind_direction", 90), ("DQF", 0)]:
            f.createVariable(name, "f8", ("v",))[:] = [val]
        f.createVariable("time", "f8", ("v",))[:] = [cycle - 2500 - 946728000]
        f.createVariable("time_bounds", "f8", ("b",))[:] = [cycle - 2500 - 946728000, cycle - 1000 - 946728000]
    item = dict(name=path.name, path=str(path), sha=hashlib.sha256(path.read_bytes()).hexdigest())
    rows = wind_rows([item, item], cycle, (25, 50, -130, -100), 500)
    assert len(rows) == 1
    assert rows[0]["actual"] == cycle - 2500
    assert rows[0]["midpoint"] == cycle - 1750


def test_sounding_download_failure_reuses_verified_archive(tmp_path, monkeypatch):
    import json
    import zipfile

    from research.wind_trace import experiment_inputs, store

    monkeypatch.setattr(experiment_inputs, "STATIONS", {"USM00072201": (25.75, -80.38)})
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    root = tmp_path / "study"
    root.mkdir()
    archive = root / "experiment" / "igra" / "USM00072201-20261215.zip"
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("USM00072201.txt", "content")
    url = "https://www.ncei.noaa.gov/pub/data/igra/data/data-y2d/USM00072201-data-beg2026.txt.zip"
    with store.db(root) as db:
        db.execute(
            "insert into files values(?,?,?,?,?,?,?,?)",
            (str(archive.relative_to(root)), url, "null", archive.stat().st_size, store.sha(archive), None, "now", "experiment"),
        )
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise OSError("offline")

    monkeypatch.setattr(store, "fetch", fail)
    monkeypatch.setattr(experiment_inputs, "_parse_station", lambda *args: [(1, 25.75, -80.38, 500, 90, 20, True)])
    assert len(experiment_inputs.sounding_rows(root, "20261215")) == 1
    assert len(experiment_inputs.sounding_rows(root, "20261215")) == 1
    receipt = json.loads((root / "experiment/soundings-20261215.json").read_text())[0]
    assert receipt["sha256"] == store.sha(archive)
    assert receipt["vintage"] == "20261215"
    assert len(calls) == 1
