"""Export one reproducible, exploratory BUFR-to-GOES link for offline replay."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb

from . import live, scans, store


def _program() -> str:
    source = Path(__file__).with_name("independent.py").read_text()
    source = source[: source.index("def compare(")]
    source = source.replace("import duckdb\n", "").replace("from . import store\n", "")
    return (
        source
        + """\nif __name__ == "__main__":
    import json, hashlib
    import netCDF4
    from pathlib import Path
    if not __debug__:
        raise SystemExit("Enable Python assertions for verification.")
    manifest = json.loads(Path("manifest.json").read_text())
    assert set(manifest["sha256"])=={"wind.bufr","goes.nc"}
    for name, sha in manifest["sha256"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == sha, name
    example = manifest["record"]
    found = None
    for rows in vectors(Path("wind.bufr")):
        selected = rows[(rows[:, 0] == example["message"]) & (rows[:, 1] == example["subset"])]
        if len(selected):
            assert len(selected) == 1 and found is None
            found = selected[0]
    assert found is not None, "BUFR observation unavailable"
    i = example["goes_index"]
    with netCDF4.Dataset("goes.nc") as f:
        assert int(f["band_id"][0])==int(found[3])
        assert f.getncattr("platform_ID")=="G"+str(int(found[2]))
        actual = [float(f[k][i]) for k in ("lat", "lon", "pressure", "wind_direction", "wind_speed")]
        time = float(f["time"][i]) + 946728000
        start, end = np.asarray(f["time_bounds"][:], dtype=float) + 946728000
    expected = found[[4, 5, 6, 7, 8]]
    delta = np.abs(np.asarray(actual) - expected)
    delta[1] = min(delta[1], abs(360-delta[1]))
    delta[3] = min(delta[3], abs(360-delta[3]))
    assert example["resolution"] == [0.00001,0.00001,0.1,0.1,1.0,1.0]
    tolerance = np.asarray(example["resolution"])[[0,1,2,4,3]] / 2 + 1e-6
    assert np.all(delta <= tolerance), (delta, tolerance)
    assert abs(time - example["goes_time_unix"]) < 1e-5
    assert abs(found[9] - example["bufr_time_unix"]) < 1e-5
    assert abs(start - example["scan_start_unix"]) < 1e-5
    assert abs(end - example["scan_end_unix"]) < 1e-5
    print(json.dumps({"status":"verified", "bufr_minus_scan_start_seconds":float(found[9]-start),
                      "interpretation":"exploratory association; assimilation unproven"}))
"""
    )


def _digest(path: Path) -> str:
    return store.sha(path)


def export(root: Path) -> dict:
    jobs = {j["sha"]: j for j in live.saved_jobs(root)}
    images = {s["sha"]: s for s in scans.available(root)}
    ambiguity = root / "matches" / "cross-scan-ambiguity.parquet"
    if not ambiguity.is_file():
        return {"status": "unavailable", "reason": "Cross-scan ambiguity ledger unavailable"}
    selected = None
    with duckdb.connect() as db:
        summary = json.loads((root / "matches" / "summary.json").read_bytes())
        if summary.get("ambiguity_sha256") != store.sha(ambiguity):
            return {"status": "unavailable", "reason": "Ambiguity ledger requires a fresh match"}
        for current in sorted(summary["results"], key=lambda x: x.get("record_file") or ""):
            if not current.get("record_file") or current.get("system") != "rap":
                continue
            path = root / "matches" / (current["goes_sha"] + "-" + current["bufr_sha"] + ".json")
            item = json.loads(path.read_text())
            if current["cache_key"] != item["cache_key"]:
                continue
            if item.get("system") != "rap" or not item.get("independent_reader_agreed"):
                continue
            job, image = jobs.get(item.get("bufr_sha")), images.get(item.get("goes_sha"))
            if not job or not image or not job.get("url") or not image.get("url"):
                continue
            for row in item.get("records", []):
                ambiguous = db.execute(
                    "select count(*) from read_parquet(?) where bufr_sha=? and message=? and subset=?",
                    [str(ambiguity), job["sha"], row["message"], row["subset"]],
                ).fetchall()[0][0]
                if not ambiguous:
                    selected = (job, image, row)
                    break
            if selected:
                break
    if not selected:
        return {"status": "unavailable", "reason": "No independently checked unambiguous RAP example"}
    job, image, row = selected
    bufr, goes = Path(job["path"]), Path(image["path"])
    if _digest(bufr) != job["sha"] or _digest(goes) != image["sha"]:
        raise ValueError("Original source hash mismatch")
    manifest = {
        "sha256": {"wind.bufr": job["sha"], "goes.nc": image["sha"]},
        "sources": {"wind.bufr": job["url"], "goes.nc": image["url"]},
        "record": row,
        "meaning": "Exploratory link. Operational assimilation is unproven.",
    }
    target = root / "evidence.zip"
    with tempfile.TemporaryDirectory(dir=root) as directory:
        temporary = Path(directory) / "evidence.zip"
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name, data in (
                ("manifest.json", json.dumps(manifest, sort_keys=True, indent=2).encode()),
                ("replay.py", _program().encode()),
            ):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
            for name, path in (("wind.bufr", bufr), ("goes.nc", goes)):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with archive.open(info, "w") as dest, path.open("rb") as src:
                    while block := src.read(1024 * 1024):
                        dest.write(block)
        temporary.replace(target)
    return {"status": "exported", "path": str(target), "sha256": _digest(target)}


def verify(root: Path) -> dict:
    archive = root / "evidence.zip"
    if not archive.is_file():
        return {"status": "unavailable", "reason": "Evidence archive unavailable"}
    with tempfile.TemporaryDirectory(dir=root) as directory:
        target = Path(directory)
        with zipfile.ZipFile(archive) as package:
            expected = {"manifest.json", "replay.py", "wind.bufr", "goes.nc"}
            if set(package.namelist()) != expected or len(package.namelist()) != len(expected):
                raise ValueError("Unexpected archive members")
            if sum(m.file_size for m in package.infolist()) > 128 * store.MIB or package.read("replay.py") != _program().encode():
                raise ValueError("Untrusted replay program or oversized evidence")
            package.extractall(target)
        result = subprocess.run([sys.executable, "-I", "replay.py"], cwd=target, capture_output=True, text=True, timeout=300)
        if result.returncode:
            return {"status": "failed", "reason": result.stderr[-1000:]}
        return json.loads(result.stdout)
