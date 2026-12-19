"""Real-data audit for the Sentinel-2 L2A SCL percentage claim.

Frozen sample frame: months 2026-01..2026-10, 34 evenly spaced items per
month from the Copernicus Data Space STAC search (anonymous metadata
search; first 100 results per month), for a 340-item frame. Downloads of
the SCL band and MTD_TL.xml need CDSE OAuth2 credentials supplied through
the environment (``CDSE_CLIENT_ID`` / ``CDSE_CLIENT_SECRET``, client
credentials grant) — never committed, never logged. Without them every
sampled unit is recorded ``unavailable`` with a ``NoCredentials`` failure
and the audit decides nothing: that outcome fails the promotion gate by
design rather than fabricating a sample.

With credentials, each tile is decided by
:func:`ingest.sentinel2.checker.check_scl_percentages` (no supplier
checksum is currently published by CDSE in a form the provenance gate
accepts, so arithmetic mismatches are recorded as diagnostics) and
cross-checked by the Lean checker. ``CLOUDY_PIXEL_PERCENTAGE`` is recorded
as a diagnostic only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAC_SEARCH = "https://catalogue.dataspace.copernicus.eu/stac/search"
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
USER_AGENT = "titanskies-sentinel2-audit/1.0"
MONTHS = [f"2026-{month:02d}" for month in range(1, 11)]
PER_MONTH = 34


def _request_json(url: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def sample_items(per_month: int) -> list[dict[str, Any]]:
    sampled: list[dict[str, Any]] = []
    seen: set[str] = set()
    for month in MONTHS:
        year, mon = int(month[:4]), int(month[5:7])
        next_year, next_mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
        payload = {
            "collections": ["sentinel-2-l2a"],
            "limit": 100,
            "datetime": f"{month}-01T00:00:00Z/{next_year}-{next_mon:02d}-01T00:00:00Z",
        }
        try:
            data = _request_json(STAC_SEARCH, payload)
        except Exception as error:
            print(f"month {month}: search failed, skipped ({type(error).__name__})", flush=True)
            continue
        features = data.get("features", [])
        if not features:
            continue
        step = max(1, len(features) // per_month)
        for feature in features[::step][:per_month]:
            if feature["id"] not in seen:
                seen.add(feature["id"])
                sampled.append(feature)
        print(f"month {month}: {len(features)} returned, picked {min(per_month, len(features[::step]))}", flush=True)
    return sampled


def _access_token() -> str | None:
    client_id = os.environ.get("CDSE_CLIENT_ID")
    client_secret = os.environ.get("CDSE_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}).encode(
        "utf-8"
    )
    request = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        token: dict[str, Any] = json.load(response)
    value = token.get("access_token")
    return str(value) if isinstance(value, str) else None


def _download(url: str, dest: Path, token: str) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {token}"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=600) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def _asset(item: dict[str, Any], *needles: str) -> dict[str, Any] | None:
    for key, asset in item.get("assets", {}).items():
        upper = key.upper()
        if all(needle in upper for needle in needles):
            return asset
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "sentinel2-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--per-month", type=int, default=PER_MONTH)
    args = parser.parse_args()

    from ingest.landsat.checker import format_fraction
    from ingest.sentinel2.checker import check_scl_percentages, count_scl
    from ingest.sentinel2.contract import load_contract
    from ingest.sentinel2.lean import check_scl_percentages_lean
    from ingest.sentinel2.reader import parse_tile_metadata, read_scl_band

    files_dir = args.cache_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    contract = load_contract()
    sampled = sample_items(args.per_month)
    print(f"sampled {len(sampled)} items", flush=True)

    token: str | None = None
    credentials_error: str | None = None
    try:
        token = _access_token()
    except Exception as error:
        credentials_error = f"{type(error).__name__}: {error}"[:200]
    has_credentials = token is not None
    print(
        f"cdse credentials: {'present' if has_credentials else 'absent'}" + (f" ({credentials_error})" if credentials_error else ""),
        flush=True,
    )

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    lean_disagreements = 0
    for item in sampled:
        item_id = item["id"]
        row: dict[str, Any] = {"itemId": item_id, "processingVersion": item.get("properties", {}).get("processing:version")}
        if not has_credentials:
            failures["NoCredentials"] = failures.get("NoCredentials", 0) + 1
            detail = credentials_error or "CDSE_CLIENT_ID/CDSE_CLIENT_SECRET not set in environment"
            row.update({"conclusive": "unavailable", "status": "unavailable", "error": f"NoCredentials: {detail}"})
            rows.append(row)
            continue
        assert token is not None
        try:
            scl_asset = _asset(item, "SCL", "20M")
            metadata_asset = _asset(item, "MTD_TL")
            if scl_asset is None or metadata_asset is None:
                raise ValueError("SCL_20m or MTD_TL.xml asset missing from STAC item")
            scl_path = files_dir / f"{item_id}_SCL.tif"
            xml_path = files_dir / f"{item_id}_MTD_TL.xml"
            if not scl_path.exists():
                _download(str(scl_asset["href"]), scl_path, token)
            if not xml_path.exists():
                _download(str(metadata_asset["href"]), xml_path, token)
            metadata = parse_tile_metadata(xml_path)
            tolerance = Fraction(1, 2 * 10**metadata.percentage_decimals) if metadata.percentage_decimals else Fraction(1, 20)
            counts = count_scl(read_scl_band(scl_path))
            result = check_scl_percentages(
                counts,
                metadata.percentages or None,
                tolerance,
                metadata.baseline,
                None,
                cloudy_pixel_percentage=metadata.cloudy_pixel_percentage,
            )
            lean_status = check_scl_percentages_lean(counts, metadata.percentages, tolerance)
            expected = result.status
            if lean_status != expected:
                lean_disagreements += 1
            max_gap = None
            if result.computed_percentages is not None and result.reported_percentages is not None:
                max_gap = max(
                    float(abs(result.computed_percentages[c] - result.reported_percentages[c])) for c in result.reported_percentages
                )
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "leanStatus": lean_status,
                    "detail": result.detail[:200],
                    "baseline": list(result.baseline) if result.baseline is not None else None,
                    "validPixels": counts.valid,
                    "maxAbsGapPercentUnverified": max_gap,
                    "localSclSha256": hashlib.sha256(scl_path.read_bytes()).hexdigest(),
                    "cloudyPixelPercentageDiagnostic": format_fraction(metadata.cloudy_pixel_percentage)
                    if metadata.cloudy_pixel_percentage is not None
                    else None,
                }
            )
        except Exception as error:  # every failure is counted, never hidden
            kind = type(error).__name__
            failures[kind] = failures.get(kind, 0) + 1
            row.update({"conclusive": "unavailable", "status": "unavailable", "error": f"{kind}: {error}"[:200]})
        rows.append(row)

    by_status: dict[str, int] = {}
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
    summary = {
        "kind": "sentinel2-real-audit",
        "schemaVersion": 1,
        "sampledItems": len(sampled),
        "decidedItems": sum(1 for r in rows if r.get("conclusive") == "ok"),
        "byStatus": by_status,
        "failures": failures,
        "leanDisagreements": lean_disagreements,
        "credentialsPresent": has_credentials,
        "contractVersion": contract.version,
        "rows": rows,
    }
    out_path = args.out or (args.cache_dir / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures} lean_disagreements={lean_disagreements}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
