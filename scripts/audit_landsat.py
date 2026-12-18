"""Real-data audit for the Landsat cloud-cover claim over public USGS STAC scenes.

Stratified sample (cloud-cover band x calendar quarter) from the Microsoft
Planetary Computer STAC collection ``landsat-c2-l2`` (the USGS Collection 2
Level-2 archive mirrored on Azure, with anonymous SAS-signed downloads).
For every sampled scene the QA_PIXEL band and MTL.txt are downloaded —
validated by TIFF magic / MTL content, so an HTML interstitial can never be
counted as data — and the promoted checker
(:func:`ingest.landsat.checker.check_cloud_cover`) decides whether the exact
QA clear percentage can agree with the MTL ``CLOUD_COVER`` value inside the
contract tolerance.

Provenance note (measured Dec 2026): public mirrors publish no usable
supplier checksum for these assets — Planetary Computer asset metadata has
none, the USGS LandsatLook STAC ``file:checksum`` values are 66-byte sha2
multihashes matching no standard hash of the served bytes, and direct
LandsatLook downloads require a USGS login. This audit therefore passes no
supplier checksum, so the checker returns SAT/UNKNOWN only, and arithmetic
feasibility is also recorded per scene as an explicitly unverified
diagnostic. The locally computed SHA-256 of every downloaded QA band is
recorded per row.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS_SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign?href="
USER_AGENT = "titanskies-landsat-audit/1.0"
CLOUD_BANDS = [(0, 10), (10, 40), (40, 70), (70, 100.01)]
QUARTERS = [
    ("2025-01-01", "2025-03-31"),
    ("2025-04-01", "2025-06-30"),
    ("2025-07-01", "2025-09-30"),
    ("2025-10-01", "2025-12-31"),
    ("2026-01-01", "2026-03-31"),
    ("2026-04-01", "2026-06-30"),
    ("2026-07-01", "2026-09-30"),
    ("2026-10-01", "2026-11-30"),
]
BBOX = [-125.0, 24.0, -66.0, 50.0]
SEARCH_LIMIT = 100


def _request_json(url: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    last_error: Exception | None = None
    for attempt in range(4):
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            method="POST" if payload is not None else "GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except Exception as error:  # USGS STAC intermittently returns 502s
            last_error = error
            time.sleep(5 * (attempt + 1) * (attempt + 1))
    raise RuntimeError(f"STAC request failed after retries: {last_error}")


def _sign(url: str) -> str:
    """Return the SAS-signed URL for one Planetary Computer asset href."""
    request = urllib.request.Request(SAS_SIGN + urllib.parse.quote(url, safe=""), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return str(json.load(response)["href"])


def _download(url: str, dest: Path) -> None:
    request = urllib.request.Request(_sign(url), headers={"User-Agent": USER_AGENT})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=600) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def sample_items(cache: Path, per_cell: int) -> list[tuple[str, dict[str, Any]]]:
    sampled: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    for lo, hi in CLOUD_BANDS:
        for start, end in QUARTERS:
            payload = {
                "collections": ["landsat-c2-l2"],
                "limit": SEARCH_LIMIT,
                "bbox": BBOX,
                "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
                "query": {"eo:cloud_cover": {"gte": lo, "lt": hi}},
            }
            try:
                data = _request_json(STAC_SEARCH, payload)
            except RuntimeError as error:
                print(f"cell cloud {lo:g}-{hi:g} {start}: search failed, skipped ({error})", flush=True)
                continue
            features = data.get("features", [])
            if not features:
                continue
            step = max(1, len(features) // per_cell)
            picked = features[::step][:per_cell]
            band = f"{lo:g}-{hi:g}"
            for feature in picked:
                if feature["id"] not in seen:
                    seen.add(feature["id"])
                    sampled.append((band, feature))
            available = f"{len(features)}+" if len(features) >= SEARCH_LIMIT else str(len(features))
            print(f"cell cloud {band} {start}..{end}: {available} available, picked {len(picked)}", flush=True)
    return sampled


def parse_cloud_cover(mtl_path: Path) -> Fraction | None:
    match = re.search(r"^\s*CLOUD_COVER\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*$", mtl_path.read_text(errors="replace"), re.MULTILINE)
    return Fraction(match.group(1)) if match else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "landsat-audit")
    parser.add_argument("--per-cell", type=int, default=15)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    from ingest.landsat.checker import check_cloud_cover, count_qa, format_fraction
    from ingest.landsat.contract import load_contract
    from ingest.landsat.reader import read_qa_band

    cache = args.cache_dir
    files = cache / "files"
    files.mkdir(parents=True, exist_ok=True)
    contract = load_contract()
    sampled = sample_items(cache, args.per_cell)
    print(f"sampled {len(sampled)} scenes", flush=True)

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    for index, (band, item) in enumerate(sampled, start=1):
        item_id = item["id"]
        props = item.get("properties", {})
        qa_asset = item["assets"]["qa_pixel"]
        mtl_asset = item["assets"]["mtl.txt"]
        qa_path = files / f"{item_id}_QA_PIXEL.tif"
        mtl_path = files / f"{item_id}_MTL.txt"
        row: dict[str, Any] = {
            "itemId": item_id,
            "cloudBand": band,
            "datetime": props.get("datetime"),
            "wrsPath": props.get("landsat:wrs_path"),
            "wrsRow": props.get("landsat:wrs_row"),
            "platform": props.get("platform"),
        }
        try:
            if not qa_path.exists():
                _download(qa_asset["href"], qa_path)
            if not mtl_path.exists():
                _download(mtl_asset["href"], mtl_path)
            if qa_path.read_bytes()[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
                qa_path.unlink(missing_ok=True)
                raise ValueError("QA_PIXEL download is not a TIFF (possible HTML interstitial)")
            local_sha256 = hashlib.sha256(qa_path.read_bytes()).hexdigest()
            reported = parse_cloud_cover(mtl_path)
            if reported is None:
                mtl_path.unlink(missing_ok=True)
                raise ValueError("MTL download has no CLOUD_COVER field")
            counts = count_qa(read_qa_band(qa_path))
            # No supplier key: no public mirror publishes a verifiable supplier
            # checksum for these assets (see module docstring), gate stays closed.
            result = check_cloud_cover(counts, reported, contract.tolerance, None)
            arithmetic_feasible = None
            if result.computed_percent is not None and reported is not None:
                arithmetic_feasible = abs(result.computed_percent - (Fraction(100) - reported)) <= contract.tolerance
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "detail": result.detail[:200],
                    "reportedPercent": format_fraction(reported) if reported is not None else None,
                    "computedPercent": format_fraction(result.computed_percent) if result.computed_percent is not None else None,
                    "usable": counts.usable,
                    "clear": counts.clear,
                    "provenanceVerified": result.provenance_verified,
                    "localSha256": local_sha256,
                    "arithmeticFeasibleUnverified": arithmetic_feasible,
                }
            )
        except Exception as error:  # every failure is counted, never hidden
            kind = type(error).__name__
            failures[kind] = failures.get(kind, 0) + 1
            row.update({"conclusive": "unavailable", "error": f"{kind}: {error}"[:200]})
        rows.append(row)
        if index % 25 == 0:
            print(f"processed {index}/{len(sampled)}", flush=True)
        if index % 10 == 0:
            time.sleep(0.2)

    by_status: dict[str, int] = {}
    by_band_status: dict[str, dict[str, int]] = {}
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
        band_counts = by_band_status.setdefault(row["cloudBand"], {})
        band_counts[key] = band_counts.get(key, 0) + 1
    summary = {
        "kind": "landsat-real-audit",
        "schemaVersion": 1,
        "sampledScenes": len(sampled),
        "byStatus": by_status,
        "byCloudBand": by_band_status,
        "failures": failures,
        "unsatScenes": [r["itemId"] for r in rows if r.get("status") == "UNSAT"],
        "arithmeticContradictionsUnverified": sum(1 for r in rows if r.get("arithmeticFeasibleUnverified") is False),
        "contractVersion": contract.version,
        "tolerancePercent": format_fraction(contract.tolerance),
        "rows": rows,
    }
    out_path = args.out or (cache / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
