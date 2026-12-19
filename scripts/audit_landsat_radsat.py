"""Real-data audit for the Landsat QA_RADSAT reserved-bit claim (Wave 0).

Stratified sample (cloud-cover band x calendar quarter) from the Microsoft
Planetary Computer STAC collection ``landsat-c2-l2``. For every sampled
scene only the QA_RADSAT band is downloaded (it compresses to a few hundred
KB because it is almost everywhere zero), validated as a TIFF, and decided
with :func:`ingest.landsat.checker.check_radsat_reserved`: the guide-pinned
reserved bits (7, 9, 10, 12-15; USGS LSDS-1619 v6 Table 6-4) must be 0 on
every pixel.

Saturation itself is a Level-1 capture phenomenon and cannot be decided
from Level-2 surface-reflectance DNs (Dec 2026 pre-flight: a scene with 54
QA-flagged saturation pixels had 0 SR pixels at DN 65535); the matched
Level-1 cross-check needs Level-1 bands, which no anonymous mirror carries
for Landsat 8/9 Collection 2, so it is not part of this audit.

Provenance note (WS5, Dec 2026): the Azure ``Content-MD5`` header on the
signed Planetary Computer href reproduces as the MD5 of the served bytes
(verified for QA_PIXEL/MTL assets in ``scripts/audit_landsat.py``); this
audit HEADs the QA_RADSAT href and passes ``supplier_content_md5``
provenance only when the decoded header equals the locally computed MD5
of the downloaded band. Scenes with reserved bits set are additionally
recorded as an explicitly unverified diagnostic. The locally computed
SHA-256 of every downloaded QA_RADSAT band is recorded per row.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS_SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign?href="
USER_AGENT = "titanskies-landsat-radsat-audit/1.0"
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
        except Exception as error:  # STAC intermittently returns 502s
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


def _verified_content_md5(href: str, local_md5: str) -> str | None:
    """Azure ``Content-MD5`` (base64) iff it decodes to the local bytes' MD5."""
    try:
        request = urllib.request.Request(_sign(href), headers={"User-Agent": USER_AGENT}, method="HEAD")
        with urllib.request.urlopen(request, timeout=120) as response:
            header = response.headers.get("Content-MD5")
        if not header:
            return None
        decoded = base64.b64decode(header, validate=True).hex()
    except Exception:
        return None
    return decoded if decoded == local_md5 else None


def sample_items(per_cell: int) -> list[tuple[str, dict[str, Any]]]:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "landsat-radsat-audit")
    parser.add_argument("--per-cell", type=int, default=15)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    from ingest.landsat.checker import check_radsat_reserved, count_radsat
    from ingest.landsat.contract import load_contract
    from ingest.landsat.reader import read_qa_band

    cache = args.cache_dir
    files = cache / "files"
    files.mkdir(parents=True, exist_ok=True)
    contract = load_contract()
    sampled = sample_items(args.per_cell)
    print(f"sampled {len(sampled)} scenes", flush=True)

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    for index, (band, item) in enumerate(sampled, start=1):
        item_id = item["id"]
        props = item.get("properties", {})
        qa_asset = item["assets"]["qa_radsat"]
        qa_path = files / f"{item_id}_QA_RADSAT.tif"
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
            if qa_path.read_bytes()[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
                qa_path.unlink(missing_ok=True)
                raise ValueError("QA_RADSAT download is not a TIFF (possible HTML interstitial)")
            qa_bytes = qa_path.read_bytes()
            local_sha256 = hashlib.sha256(qa_bytes).hexdigest()
            content_md5 = _verified_content_md5(qa_asset["href"], hashlib.md5(qa_bytes).hexdigest())
            provenance = {"supplier_content_md5": content_md5} if content_md5 else None
            counts = count_radsat(read_qa_band(qa_path))
            result = check_radsat_reserved(counts, provenance)
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "detail": result.detail[:200],
                    "totalPixels": counts.total,
                    "reservedNonzero": counts.reserved_nonzero,
                    "reservedViolatedUnverified": counts.reserved_nonzero > 0,
                    "terrainOcclusionPixels": counts.terrain_occlusion,
                    "bandSaturationCounts": {str(band_id): count for band_id, count in counts.band_saturation},
                    "provenanceVerified": result.provenance_verified,
                    "supplierContentMd5Matches": content_md5 is not None,
                    "localSha256": local_sha256,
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
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
    summary = {
        "kind": "landsat-radsat-real-audit",
        "schemaVersion": 1,
        "sampledScenes": len(sampled),
        "byStatus": by_status,
        "failures": failures,
        "reservedViolatedScenesUnverified": [r["itemId"] for r in rows if r.get("reservedViolatedUnverified")],
        "totalSaturationFlaggedPixels": sum(sum(r.get("bandSaturationCounts", {}).values()) for r in rows if r.get("conclusive") == "ok"),
        "contractVersion": contract.version,
        "ruleSetVersion": contract.rule_set_version,
        "reservedBits": list(contract.radsat_reserved_bits),
        "rows": rows,
    }
    out_path = args.out or (cache / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
