"""Real-data audit for the VIIRS active-fire claim over LAADS/LPCLOUD granules.

Sampled VNP14IMG / VJ114IMG / VJ214IMG granules (CONUS, fire-season windows)
are found through NASA CMR, downloaded with the operator's Earthdata token
(from ``EARTHDATA_TOKEN`` in the environment or the repo ``.env``; the value
is never printed), and decided with the promoted checker
(:func:`ingest.viirs.checker.check_counts_and_frp`): per-class mask/record
count equality and exact FRP sums. The record index base is inferred per
granule from edge evidence (an index of 0 forces base 0; an index equal to
the dimension forces base 1); when both bases are consistent the row is
flagged ambiguous and both checker runs are recorded.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CMR_GRANULES = "https://cmr.earthdata.nasa.gov/search/granules.json"
CMR_COLLECTIONS = "https://cmr.earthdata.nasa.gov/search/collections.json"
SHORT_NAMES = ["VNP14IMG", "VJ114IMG", "VJ214IMG"]
WINDOWS = [
    ("2026-06-01", "2026-06-07"),
    ("2026-07-15", "2026-07-21"),
    ("2026-08-10", "2026-08-16"),
    ("2026-09-01", "2026-09-07"),
]
BBOX = "-125,24,-66,50"
PER_WINDOW = 12


def load_token() -> str:
    token = os.environ.get("EARTHDATA_TOKEN", "")
    if not token:
        env_path = ROOT / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith("EARTHDATA_TOKEN="):
                    token = line.split("=", 1)[1].strip().strip('"').strip("'")
    return token


def get_json(url: str) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                return json.load(response)
        except Exception as error:
            last = error
            time.sleep(5 * (attempt + 1) ** 2)
    raise RuntimeError(f"CMR request failed after retries: {last}")


def collection_concept(short_name: str) -> str:
    data = get_json(f"{CMR_COLLECTIONS}?short_name={short_name}&page_size=5")
    for entry in data["feed"]["entry"]:
        if entry.get("short_name") == short_name:
            return str(entry["id"])
    raise RuntimeError(f"no CMR collection for {short_name}")


def download(url: str, token: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(request, timeout=900) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def infer_bases(mask_shape: tuple[int, int], lines: Any, samples: Any) -> tuple[list[int], str]:
    import numpy as np

    lines_arr = np.asarray(lines).ravel()
    samples_arr = np.asarray(samples).ravel()
    if lines_arr.size == 0:
        return [0, 1], "no-records"
    valid0 = bool(lines_arr.min() >= 0 and lines_arr.max() < mask_shape[0] and samples_arr.min() >= 0 and samples_arr.max() < mask_shape[1])
    valid1 = bool(
        lines_arr.min() >= 1 and lines_arr.max() <= mask_shape[0] and samples_arr.min() >= 1 and samples_arr.max() <= mask_shape[1]
    )
    if valid0 and valid1:
        return [0, 1], "ambiguous"
    if valid0:
        return [0], "edge"
    if valid1:
        return [1], "edge"
    return [0, 1], "out-of-range-for-both"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "viirs-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--per-window", type=int, default=PER_WINDOW)
    args = parser.parse_args()

    from ingest.viirs.checker import check_counts_and_frp
    from ingest.viirs.reader import read_viirs

    token = load_token()
    if not token:
        print("EARTHDATA_TOKEN missing (env or repo .env)", file=sys.stderr)
        return 2
    files = args.cache_dir / "files"
    files.mkdir(parents=True, exist_ok=True)
    concepts = {name: collection_concept(name) for name in SHORT_NAMES}
    print(f"collections: {concepts}", flush=True)

    sampled: list[tuple[str, dict[str, Any]]] = []
    for short_name in SHORT_NAMES:
        for start, end in WINDOWS:
            params = (
                f"collection_concept_id={concepts[short_name]}&temporal={start}T00:00:00Z,{end}T23:59:59Z&bounding_box={BBOX}&page_size=100"
            )
            data = get_json(f"{CMR_GRANULES}?{params}")
            entries = data["feed"]["entry"]
            step = max(1, len(entries) // args.per_window)
            picked = entries[::step][: args.per_window]
            print(f"{short_name} {start}..{end}: {len(entries)} granules, picked {len(picked)}", flush=True)
            sampled.extend((short_name, entry) for entry in picked)

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    for index, (short_name, entry) in enumerate(sampled, start=1):
        title = str(entry["title"])
        url = next(link["href"] for link in entry["links"] if "data" in link.get("rel", ""))
        dest = files / f"{title}.h5"
        row: dict[str, Any] = {"collection": short_name, "granule": title}
        try:
            if not dest.exists():
                download(url, token, dest)
            if dest.read_bytes()[:4] != b"\x89HDF":
                raise ValueError("downloaded file is not HDF5")
            granule = read_viirs(dest)
            unique_bases, basis = infer_bases(tuple(granule.mask.shape), granule.lines, granule.samples)
            row["indexBaseBasis"] = basis
            row["uniqueBase"] = unique_bases[0] if len(unique_bases) == 1 else None
            row["maskShape"] = list(granule.mask.shape)
            row["recordCount"] = int(len(granule.lines))
            statuses: dict[str, str] = {}
            for base in (0, 1):
                result = check_counts_and_frp(
                    granule.mask,
                    granule.lines,
                    granule.samples,
                    granule.frp,
                    index_base=base,
                )
                statuses[str(base)] = result.status
            row["statusByBase"] = statuses
            row["conclusive"] = "ok"
        except Exception as error:
            kind = type(error).__name__
            failures[kind] = failures.get(kind, 0) + 1
            row.update({"conclusive": "unavailable", "error": f"{kind}: {error}"[:200]})
        rows.append(row)
        if index % 10 == 0:
            print(f"processed {index}/{len(sampled)}", flush=True)

    # Pin each collection's index base from granules whose edge evidence is
    # unique; ambiguous granules are then reported under the pinned base.
    pinned_base: dict[str, int | None] = {}
    for short_name in SHORT_NAMES:
        votes = {r["uniqueBase"] for r in rows if r.get("collection") == short_name and r.get("uniqueBase") is not None}
        pinned_base[short_name] = next(iter(votes)) if len(votes) == 1 else None
    for row in rows:
        pinned: int | None = pinned_base.get(str(row.get("collection", "")))
        row["pinnedBase"] = pinned
        if pinned is not None and "statusByBase" in row:
            row["status"] = row["statusByBase"][str(pinned)]
        elif "statusByBase" in row:
            row["status"] = "UNPINNED"
    by_status: dict[str, int] = {}
    by_base: dict[str, dict[str, int]] = {"0": {}, "1": {}}
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
        for base_key, status in row.get("statusByBase", {}).items():
            by_base[base_key][status] = by_base[base_key].get(status, 0) + 1
    summary = {
        "kind": "viirs-real-audit",
        "schemaVersion": 1,
        "sampledGranules": len(sampled),
        "pinnedBaseByCollection": pinned_base,
        "byStatus": by_status,
        "byBase": by_base,
        "failures": failures,
        "unsatGranules": [r["granule"] for r in rows if r.get("status") == "UNSAT"],
        "rows": rows,
    }
    out_path = args.out or (args.cache_dir / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
