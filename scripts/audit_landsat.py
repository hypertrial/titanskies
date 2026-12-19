"""Real-data diagnostic audit for the Landsat cloud-cover comparison.

Stratified sample (cloud-cover band x calendar quarter) from the Microsoft
Planetary Computer STAC collection ``landsat-c2-l2`` (the USGS Collection 2
Level-2 archive mirrored on Azure, with anonymous SAS-signed downloads).
For every sampled scene the QA_PIXEL band and MTL.txt are downloaded —
validated by TIFF magic / MTL content, so an HTML interstitial can never be
counted as data — and the diagnostic checker
(:func:`ingest.landsat.checker.check_cloud_cover`) reports the exact QA
clear percentage, the expected clear percentage ``100 - CLOUD_COVER``, and
their signed gap. Under contract v2 (``landsat-qa-v2``) the cloud-cover
comparison is diagnostic-only and never issues a verdict: the December
2026 audit found the MTL ``CLOUD_COVER`` percentage (a CFMask scene
percentage over the entire WRS scene) and the QA clear-bit fraction over
usable pixels are different quantities that routinely differ by several
percentage points (median absolute gap 3.08 points over 480 scenes), so
this audit reports the gap distribution rather than contradictions. The
promoted verdict claim is the QA_RADSAT reserved-bit discipline, audited
by ``scripts/audit_landsat_radsat.py``.

Provenance note (measured Dec 2026, WS5): Planetary Computer serves these
assets from Azure Blob, whose ``Content-MD5`` response header (base64 MD5)
reproduces as the MD5 of the exact served bytes (verified on 6 scenes /
12 assets: QA_PIXEL + MTL). This audit HEADs the signed QA_PIXEL href,
base64-decodes that header, and records it as ``supplier_content_md5``
provenance only when it equals the locally computed MD5 of the downloaded
bytes; any mismatch or failed HEAD records nothing. Under v2 that
provenance is recorded for byte identity only — the diagnostic cloud
comparison is never gated by it (the supplier-provenance gate decides
the QA_RADSAT verdict claim in ``scripts/audit_landsat_radsat.py``). The
USGS LandsatLook STAC ``file:checksum`` is likewise a SHA-512 multihash
(132 hex chars: ``1340`` prefix + digest) whose suffix matches the same
served bytes, but this audit downloads from Planetary Computer, so the
Content-MD5 form is the one wired here. The locally computed SHA-256 of
every downloaded QA band is recorded per row.
"""

from __future__ import annotations

import argparse
import base64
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


def _verified_content_md5(href: str, local_md5: str) -> str | None:
    """Azure ``Content-MD5`` (base64) of the signed asset, iff it is the MD5 of the local bytes.

    The blob ETag (``0x...``) is an opaque Azure version id, not a digest,
    and is never used. Any HEAD/decode/match failure returns ``None`` so
    the caller records no provenance identity for the row.
    """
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
            qa_bytes = qa_path.read_bytes()
            local_sha256 = hashlib.sha256(qa_bytes).hexdigest()
            local_md5 = hashlib.md5(qa_bytes).hexdigest()
            # Supplier provenance identity only on a verified match: the
            # Azure Content-MD5 header must decode to the MD5 of these
            # bytes. Under v2 it gates nothing; the cloud comparison is
            # a diagnostic and records it for byte identity.
            content_md5 = _verified_content_md5(qa_asset["href"], local_md5)
            provenance = {"supplier_content_md5": content_md5} if content_md5 else None
            reported = parse_cloud_cover(mtl_path)
            if reported is None:
                mtl_path.unlink(missing_ok=True)
                raise ValueError("MTL download has no CLOUD_COVER field")
            counts = count_qa(read_qa_band(qa_path))
            result = check_cloud_cover(counts, reported, provenance)
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "detail": result.detail[:200],
                    "reportedPercent": format_fraction(reported) if reported is not None else None,
                    "computedPercent": format_fraction(result.computed_percent) if result.computed_percent is not None else None,
                    "expectedClearPercent": format_fraction(result.expected_clear_percent)
                    if result.expected_clear_percent is not None
                    else None,
                    "gapPercent": format_fraction(result.gap_percent) if result.gap_percent is not None else None,
                    "usable": counts.usable,
                    "clear": counts.clear,
                    "provenanceVerified": result.provenance_verified,
                    "supplierContentMd5": content_md5,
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

    def _median(values: list[Fraction]) -> Fraction | None:
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def _abs_gap(row: dict[str, Any]) -> Fraction | None:
        gap = row.get("gapPercent")
        return abs(Fraction(gap)) if isinstance(gap, str) else None

    diagnostic_gaps = [gap for row in rows if row.get("conclusive") == "ok" and (gap := _abs_gap(row)) is not None]
    median_gap = _median(diagnostic_gaps)
    bands: dict[str, dict[str, Any]] = {}
    for row in rows:
        info = bands.setdefault(row["cloudBand"], {"diagnosticScenes": 0, "gaps": []})
        if row.get("conclusive") == "ok" and (gap := _abs_gap(row)) is not None:
            info["diagnosticScenes"] += 1
            info["gaps"].append(gap)
    by_band_gap: dict[str, Any] = {}
    for band, info in bands.items():
        band_median = _median(info["gaps"])
        by_band_gap[band] = {
            "diagnosticScenes": info["diagnosticScenes"],
            "medianAbsGapPercent": format_fraction(band_median) if band_median is not None else None,
        }
    summary = {
        "kind": "landsat-cloud-diagnostic-audit",
        "schemaVersion": 2,
        "sampledScenes": len(sampled),
        "diagnosticScenes": len(diagnostic_gaps),
        "medianAbsGapPercent": format_fraction(median_gap) if median_gap is not None else None,
        "byCloudBand": by_band_gap,
        "failures": failures,
        "contractVersion": contract.version,
        "interpretationId": contract.interpretation_id,
        "rows": rows,
    }
    out_path = args.out or (cache / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {out_path}: diagnosticScenes={len(diagnostic_gaps)} medianAbsGap={summary['medianAbsGapPercent']} failures={failures}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
