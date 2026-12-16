"""Decode NCEP BUFR using an isolated NOAA reader and retain provenance."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path


def _hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _one(root: Path, job: dict) -> dict:
    import duckdb

    path = Path(job["path"])
    sha = job["sha"]
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha) or not path.is_file() or _hash(path) != sha:
        raise ValueError("Input digest mismatch")
    python = root / "tools/ncep/bin/python"
    if not python.is_file():
        raise RuntimeError("NOAA NCEPLIBS Python environment is unavailable")
    dest = root / "decoded" / (sha + ".parquet")
    dest.parent.mkdir(parents=True, exist_ok=True)
    worker = Path(__file__).with_name("decoder_worker.py")
    stream = job.get("stream", "satwnd")
    if stream not in ("satwnd", "satwhr"):
        raise ValueError("Unexpected wind stream")
    worker_sha = hashlib.sha256((_hash(worker) + stream).encode()).hexdigest()
    reader_files = [
        python,
        *sorted((root / "tools/ncep/conda-meta").glob("nceplibs-bufr-*.json")),
        *sorted((root / "tools/ncep/lib").glob("libbufr*.dylib")),
        *sorted((root / "tools/ncep/lib").glob("python*/site-packages/_bufrlib*.so")),
    ]
    reader_sha = hashlib.sha256("".join(_hash(item) for item in reader_files if item.is_file()).encode()).hexdigest()
    receipt = dest.with_suffix(".json")
    if dest.exists() and receipt.exists():
        try:
            record = json.loads(receipt.read_text())
            if record == {"input_sha": sha, "worker_sha": worker_sha, "reader_sha": reader_sha, "output_sha": _hash(dest)}:
                return {"sha": sha, "status": "cached", "path": str(dest), "independent_decoder": "unavailable"}
        except (OSError, ValueError):
            pass
    # Retain the prior data file until replacement but revoke stale approvals
    # before invoking a changed worker, even if it fails or emits no rows.
    receipt.unlink(missing_ok=True)
    (root / "secondary" / receipt.name).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp = Path(tmp)
        rows = tmp / "rows.jsonl.gz"
        proc = subprocess.run([str(python), str(worker), stream, str(path), str(rows)], capture_output=True, text=True, timeout=1800)
        if proc.returncode != 0 or not rows.exists():
            raise ValueError("NCEPLIBS decoder failed: " + proc.stderr[-500:])
        try:
            summary = json.loads(proc.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError) as exc:
            raise ValueError("Invalid decoder status") from exc
        if not summary["rows"]:
            return {"sha": sha, "status": "no_goes_vectors", **summary}
        con = duckdb.connect()
        try:
            con.execute(
                "CREATE TABLE observations AS SELECT *, 0.00001::DOUBLE AS lat_resolution, 0.00001::DOUBLE AS lon_resolution, "
                "0.1::DOUBLE AS pressure_resolution, 0.1::DOUBLE AS speed_resolution, 1.0::DOUBLE AS direction_resolution, "
                "1.0::DOUBLE AS time_resolution, 'unavailable'::VARCHAR AS independent_decoder FROM read_json_auto(?)",
                [str(rows)],
            )
            con.execute("COPY observations TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(tmp / "result.parquet")])
        finally:
            con.close()
        result = tmp / "result.parquet"
        if result.stat().st_size > 128 * 1024**2:
            raise OSError("Decoded product exceeds per-file retention allowance")
        record = {"input_sha": sha, "worker_sha": worker_sha, "reader_sha": reader_sha, "output_sha": _hash(result)}
        (tmp / "receipt.json").write_text(json.dumps(record, sort_keys=True))
        os.replace(result, dest)
        os.replace(tmp / "receipt.json", receipt)
    return {"sha": sha, "status": "decoded", "path": str(dest), **summary, "independent_decoder": "unavailable"}


def decode(root: Path, jobs: list[dict], workers: int = 4) -> dict:
    if not 1 <= workers <= 4:
        raise ValueError("Use 1 to 4 decoder workers")
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [(job, pool.submit(_one, root, job)) for job in jobs]
        for job, future in futures:
            try:
                results.append(future.result())
            except Exception as exc:  # Record a failed file and continue its independent peers.
                results.append({"sha": job.get("sha"), "status": "unavailable", "reason": str(exc)})
    return {"files": results, "independent_decoder": "unavailable"}
