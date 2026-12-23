"""Seal gateway and national forecasts together. Create a local timestamp request only."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal(pilot, ordered, output):
    metadata = json.loads((pilot / "inputs.json").read_bytes())
    if sha(pilot / "forecast.csv") != metadata["forecast_sha256"]:
        raise ValueError("modified forecast")
    here = Path(__file__).parent
    if sha(here / "boundary_forecast.py") != metadata["model_sha256"]:
        raise ValueError("modified forecast logic")
    sources = [
        here / name
        for name in (
            "boundary_capture.py",
            "boundary_fetch.py",
            "boundary_order.py",
            "boundary_forecast.py",
            "boundary_commit.py",
            "trace_pilot.py",
            "trace_compare.py",
            "trace_wis.py",
        )
    ]
    files = [
        pilot / "inputs.json",
        pilot / "forecast.csv",
        ordered,
        ordered.parent / "index.csv",
        Path("docs/research/source412/trace-validation.md"),
        *sources,
    ]
    record = {
        "files": {p.name: sha(p) for p in files},
        "scope": "pilot, overlapping collection, no prospective credit",
        "gateway": "each frame separately, all uniform-width fields, raw scaled units, include nulls",
        "national": "Belgian fixed roster, first four fields jointly including absence, auxiliary humidity and rain",
    }
    output.mkdir(parents=True, exist_ok=False)
    manifest = output / "commitment.json"
    manifest.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
    subprocess.run(["openssl", "ts", "-query", "-sha256", "-digest", sha(manifest), "-cert", "-out", output / "request.tsq"], check=True)
    print(sha(manifest))


if __name__ == "__main__":
    seal(*map(Path, sys.argv[1:]))
