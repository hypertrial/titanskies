"""Run full sample captures for a manifest, resumable JSONL output (tooling only).

Usage: run_captures.py MANIFEST.json OUT.jsonl [--limit N]
Each output line: manifest entry merged with forensics.sample_file() result,
plus synthetic-control entries when the manifest contains stratum SYNTHETIC
(path generated on the fly under evidence/synthetic/).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
for p in (str(ROOT), str(BUNDLE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from forensics import sample_file  # noqa: E402


def synthetic_files() -> list[dict]:
    spec = importlib.util.spec_from_file_location("fire_fixtures", ROOT / "tests" / "python" / "fire" / "fixtures.py")
    assert spec and spec.loader
    fx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fx)
    outdir = BUNDLE / "evidence" / "synthetic"
    outdir.mkdir(parents=True, exist_ok=True)
    entries = []
    # True-zero singleton: decoder must recompute min 0 and judge SAT.
    p1 = outdir / "synthetic-truezero-singleton.nc"
    fx.write_synthetic_netcdf(p1, [fx.singleton_pixel(power=0.0)])
    entries.append({"stratum": "SYNTHETIC_truezero_singleton", "name": p1.name, "path": str(p1)})
    # Pair {0, 50}: recomputed min 0, mean 25.
    p2 = outdir / "synthetic-truezero-pair.nc"
    fx.write_synthetic_netcdf(p2, [
        fx.singleton_pixel(row=2, col=3, power=0.0),
        fx.singleton_pixel(row=2, col=4, power=50.0),
    ])
    entries.append({"stratum": "SYNTHETIC_truezero_pair", "name": p2.name, "path": str(p2)})
    # CONTROL: reported min forced to 0 while pixels are {50, 80} (min-specific defect shape).
    p3 = outdir / "synthetic-forced-zero-min.nc"
    fx.write_synthetic_netcdf(
        p3,
        [fx.singleton_pixel(row=2, col=3, power=50.0), fx.singleton_pixel(row=2, col=4, power=80.0)],
        reported_override={"power": {"minimum": 0.0}},
    )
    entries.append({"stratum": "SYNTHETIC_forced_zero_min", "name": p3.name, "path": str(p3)})
    return entries


def main() -> int:
    manifest_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "sample-manifest" in manifest_path.name or any(e.get("stratum") == "INCLUDE_SYNTHETIC" for e in entries):
        entries = [e for e in entries if e.get("stratum") != "INCLUDE_SYNTHETIC"] + synthetic_files()
    done: set[str] = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["name"])
    count = 0
    with out_path.open("a", encoding="utf-8") as fh:
        for e in entries:
            if e["name"] in done:
                continue
            if limit is not None and count >= limit:
                break
            try:
                capture = sample_file(Path(e["path"]))
                rec = {**e, "capture": capture, "error": None}
            except Exception as exc:  # noqa: BLE001
                rec = {**e, "capture": None, "error": str(exc)}
            fh.write(json.dumps(rec, default=str) + "\n")
            fh.flush()
            count += 1
            print("captured", e["stratum"], e["name"], "error=", rec["error"], flush=True)
    print(f"new captures: {count}; total done: {len(done) + count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
