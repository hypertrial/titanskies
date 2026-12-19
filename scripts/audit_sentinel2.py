"""Real-data audit for the Sentinel-2 L2A SCL percentage claim.

Frozen sample frame: months 2026-01..2026-10, 34 evenly spaced items per
month from the Copernicus Data Space STAC search (anonymous metadata
search; first 100 results per month), for a 340-item frame. CDSE asset
hrefs are ``s3://eodata/...``, so downloads need CDSE **S3 keys**
(``CDSE_S3_ACCESS_KEY`` / ``CDSE_S3_SECRET_KEY``, from the CDSE S3
credentials manager) supplied through the environment — never committed,
never logged. Sentinel Hub OAuth client credentials
(``CDSE_CLIENT_ID`` / ``CDSE_CLIENT_SECRET``) yield tokens the OData/S3
download services reject (`DAT-ZIP-609`) and are not sufficient. Without
S3 keys every sampled unit is recorded ``unavailable`` and the audit
decides nothing: that outcome fails the promotion gate by design rather
than fabricating a sample.

With credentials, each tile is decided by
:func:`ingest.sentinel2.checker.check_scl_percentages` and
cross-checked by the Lean checker. ``CLOUDY_PIXEL_PERCENTAGE`` is recorded
as a diagnostic only.

Provenance note (measured Dec 2026, WS5): CDSE STAC ``file:checksum``
values are multihash hex strings whose trailing 64 hex chars are the
SHA3-256 of the served bytes (SCL assets: ``1620`` prefix, 68 chars;
MTD_TL.xml: ``d50120`` prefix, 70 chars; verified 6/6 assets), and the
CDSE S3 single-part ETag is the MD5 of the served bytes (verified 6/6).
The audit passes ``supplier_checksum_sha3_256`` / ``stac_checksum`` /
``supplier_s3_etag_md5`` provenance only when the corresponding digest
equals the locally computed digest of the downloaded bytes; a multipart
ETag (``<md5>-<n>``), a failed HEAD, or any mismatch passes nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime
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


def _month_range(start: str, end: str) -> list[str]:
    year, month = int(start[:4]), int(start[5:7])
    end_year, end_month = int(end[:4]), int(end[5:7])
    months: list[str] = []
    while (year, month) <= (end_year, end_month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return months


def _request_json(url: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def sample_items(per_month: int, months: list[str] | None = None) -> list[dict[str, Any]]:
    sampled: list[dict[str, Any]] = []
    seen: set[str] = set()
    for month in months or MONTHS:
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


class MissingS3Credentials(RuntimeError):
    """An s3:// CDSE asset needs S3 keys (CDSE_S3_ACCESS_KEY/CDSE_S3_SECRET_KEY)."""


def _s3_credentials() -> tuple[str, str] | None:
    access_key = os.environ.get("CDSE_S3_ACCESS_KEY") or os.environ.get("CDSE_ACCESS_KEY_ID")
    secret_key = os.environ.get("CDSE_S3_SECRET_KEY") or os.environ.get("CDSE_SECRET_ACCESS_KEY")
    if access_key and secret_key:
        return access_key, secret_key
    return None


def _s3_signed_request(href: str, access_key: str, secret_key: str, method: str) -> urllib.request.Request:
    """One SigV4-signed CDSE S3 request (stdlib only, no boto3 dependency)."""
    bucket, _, key = href.removeprefix("s3://").partition("/")
    host = "eodata.dataspace.copernicus.eu"
    region = "eu-west-1"
    now = datetime.now(UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    canonical_uri = "/" + bucket + "/" + urllib.parse.quote(key, safe="/")
    canonical_headers = f"host:{host}\nx-amz-content-sha256:UNSIGNED-PAYLOAD\nx-amz-date:{amz_date}\n"
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([method, canonical_uri, "", canonical_headers, signed_headers, "UNSIGNED-PAYLOAD"])
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode()).hexdigest()])

    def _sign(key_bytes: bytes, message: str) -> bytes:
        return hmac.new(key_bytes, message.encode(), hashlib.sha256).digest()

    signing_key = _sign(_sign(_sign(_sign(b"AWS4" + secret_key.encode(), date_stamp), region), "s3"), "aws4_request")
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    authorization = f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed_headers}, Signature={signature}"
    return urllib.request.Request(
        f"https://{host}{canonical_uri}",
        headers={
            "User-Agent": USER_AGENT,
            "Authorization": authorization,
            "x-amz-content-sha256": "UNSIGNED-PAYLOAD",
            "x-amz-date": amz_date,
        },
        method=method,
    )


def _s3_etag(href: str, access_key: str, secret_key: str) -> str | None:
    """The object's S3 ETag (quotes stripped), or ``None`` when HEAD fails.

    Single-part objects carry the MD5 of their bytes as the ETag;
    multipart objects carry ``<md5>-<n>``, which the caller compares
    against the local MD5 and therefore never accepts as provenance.
    """
    try:
        request = _s3_signed_request(href, access_key, secret_key, "HEAD")
        with urllib.request.urlopen(request, timeout=120) as response:
            etag = response.headers.get("ETag")
    except Exception:
        return None
    return etag.strip().strip('"') if etag else None


def _download_s3(href: str, dest: Path, access_key: str, secret_key: str) -> None:
    """GET one s3://eodata/... object via SigV4."""
    request = _s3_signed_request(href, access_key, secret_key, "GET")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=600) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def _download_asset(asset: dict[str, Any], dest: Path, token: str | None, s3_credentials: tuple[str, str] | None) -> None:
    href = str(asset["href"])
    if href.startswith("s3://"):
        if s3_credentials is None:
            raise MissingS3Credentials(
                "CDSE asset href is s3:// but no S3 keys are set (CDSE_S3_ACCESS_KEY/CDSE_S3_SECRET_KEY in .env); "
                "Sentinel Hub OAuth client credentials (CDSE_CLIENT_ID/SECRET) cannot download eodata objects"
            )
        _download_s3(href, dest, s3_credentials[0], s3_credentials[1])
        return
    if token is None:
        raise MissingS3Credentials("HTTPS asset download needs an OAuth token (CDSE_CLIENT_ID/CDSE_CLIENT_SECRET)")
    _download(href, dest, token)


def _asset(item: dict[str, Any], *needles: str) -> dict[str, Any] | None:
    for key, asset in item.get("assets", {}).items():
        upper = key.upper()
        if all(needle in upper for needle in needles):
            return asset
    return None


def _baseline_from_item(item: dict[str, Any]) -> tuple[int, int] | None:
    """Processing baseline from STAC (`processing:version` 05.11 or the N0511 item-id segment).

    MTD_TL.xml carries no baseline element (pinned on a real file Dec 2026),
    so the audit takes the baseline from STAC metadata.
    """
    version = str(item.get("properties", {}).get("processing:version", ""))
    parts = version.strip().split(".")
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        return int(parts[0]), int(parts[1])
    import re

    match = re.search(r"_N(\d{2})(\d{2})_", item.get("id", ""))
    if match:
        return int(match.group(1)), int(match.group(2))
    return None


def _metadata_asset(item: dict[str, Any]) -> dict[str, Any] | None:
    """MTD_TL.xml asset: CDSE keys it `granule_metadata` (title/href carry the filename)."""
    for asset in item.get("assets", {}).values():
        href = str(asset.get("href", ""))
        title = str(asset.get("title", ""))
        if href.upper().endswith("MTD_TL.XML") or title.upper() == "MTD_TL.XML":
            return asset
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "sentinel2-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--per-month", type=int, default=PER_MONTH)
    parser.add_argument("--start-month", default="2026-01", help="first frame month YYYY-MM (default 2026-01)")
    parser.add_argument("--end-month", default="2026-10", help="last frame month YYYY-MM inclusive (default 2026-10)")
    args = parser.parse_args()

    from ingest.landsat.checker import format_fraction
    from ingest.sentinel2.checker import check_scl_percentages, count_scl
    from ingest.sentinel2.contract import load_contract
    from ingest.sentinel2.lean import check_scl_percentages_lean
    from ingest.sentinel2.reader import parse_tile_metadata, read_scl_band

    files_dir = args.cache_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    contract = load_contract()
    sampled = sample_items(args.per_month, _month_range(args.start_month, args.end_month))
    print(f"sampled {len(sampled)} items", flush=True)

    token: str | None = None
    credentials_error: str | None = None
    try:
        token = _access_token()
    except Exception as error:
        credentials_error = f"{type(error).__name__}: {error}"[:200]
    s3_credentials = _s3_credentials()
    has_credentials = token is not None or s3_credentials is not None
    print(
        f"cdse credentials: oauth_token={'present' if token else 'absent'} s3_keys={'present' if s3_credentials else 'absent'}"
        + (f" ({credentials_error})" if credentials_error else ""),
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
            detail = (
                credentials_error
                or "neither S3 keys (CDSE_S3_ACCESS_KEY/CDSE_S3_SECRET_KEY) nor OAuth client credentials set in environment"
            )
            row.update({"conclusive": "unavailable", "status": "unavailable", "error": f"NoCredentials: {detail}"})
            rows.append(row)
            continue
        try:
            scl_asset = _asset(item, "SCL", "20M")
            metadata_asset = _metadata_asset(item)
            if scl_asset is None or metadata_asset is None:
                raise ValueError("SCL_20m or MTD_TL.xml asset missing from STAC item")
            scl_path = files_dir / f"{item_id}_SCL.tif"
            xml_path = files_dir / f"{item_id}_MTD_TL.xml"
            if not scl_path.exists():
                _download_asset(scl_asset, scl_path, token, s3_credentials)
            if not xml_path.exists():
                _download_asset(metadata_asset, xml_path, token, s3_credentials)
            metadata = parse_tile_metadata(xml_path)
            tolerance = Fraction(1, 2 * 10**metadata.percentage_decimals) if metadata.percentage_decimals else Fraction(1, 20)
            counts = count_scl(read_scl_band(scl_path))
            baseline = metadata.baseline or _baseline_from_item(item)
            # Supplier provenance only on verified matches (WS5, Dec 2026):
            # CDSE STAC file:checksum is a multihash whose trailing 64 hex
            # chars are the SHA3-256 of the served bytes, and the S3
            # single-part ETag is their MD5. Local hashes alone never count.
            scl_bytes = scl_path.read_bytes()
            scl_sha256 = hashlib.sha256(scl_bytes).hexdigest()
            scl_sha3_256 = hashlib.sha3_256(scl_bytes).hexdigest()
            scl_md5 = hashlib.md5(scl_bytes).hexdigest()
            metadata_sha3_256 = hashlib.sha3_256(xml_path.read_bytes()).hexdigest()
            scl_suffix = str(scl_asset.get("file:checksum", "")).strip().lower()[-64:]
            metadata_suffix = str(metadata_asset.get("file:checksum", "")).strip().lower()[-64:]
            scl_checksum_matches = scl_suffix == scl_sha3_256
            metadata_checksum_matches = metadata_suffix == metadata_sha3_256
            scl_etag = None
            if s3_credentials is not None and str(scl_asset.get("href", "")).startswith("s3://"):
                scl_etag = _s3_etag(str(scl_asset["href"]), s3_credentials[0], s3_credentials[1])
            scl_etag_matches = scl_etag is not None and scl_etag.lower() == scl_md5
            provenance: dict[str, str] = {}
            if scl_checksum_matches:
                provenance["supplier_checksum_sha3_256"] = scl_suffix
            # The metadata digest alone must never satisfy the gate: the
            # verdict compares SCL percentages against the SCL band, so
            # provenance requires the SCL bytes themselves to verify.
            # The MTD_TL.xml digest is recorded only alongside an SCL match.
            if metadata_checksum_matches and (scl_checksum_matches or scl_etag_matches):
                provenance["stac_checksum"] = metadata_suffix
            if scl_etag_matches:
                provenance["supplier_s3_etag_md5"] = scl_md5
            result = check_scl_percentages(
                counts,
                metadata.percentages or None,
                tolerance,
                baseline,
                provenance or None,
                cloudy_pixel_percentage=metadata.cloudy_pixel_percentage,
            )
            lean_status = check_scl_percentages_lean(counts, metadata.percentages, tolerance)
            # The Lean checker decides the arithmetic claim without the
            # provenance gate: a gated UNKNOWN expects Lean UNSAT.
            expected = "UNSAT" if result.status == "UNKNOWN" and "provenance gate" in result.detail else result.status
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
                    "localSclSha256": scl_sha256,
                    "sclStacSha3Matches": scl_checksum_matches,
                    "metadataStacSha3Matches": metadata_checksum_matches,
                    "sclS3EtagMd5Matches": scl_etag_matches,
                    "sclS3EtagMd5": scl_md5 if scl_etag_matches else None,
                    "provenanceVerified": result.provenance_verified,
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
