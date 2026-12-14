from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.fire.discovery import ObjectInfo, hourly_prefix
from ingest.fire.download import download_object, scan_start_from_key
from ingest.fire.pipeline import audit_path
from ingest.fire.policies import FireContract, format_fraction

# Historical investigation reference (May 25-31, 2026 UTC, 2,016 unique scans).
# Used ONLY for the comparison report; never in production audit logic.
REFERENCE_COUNTS: dict[str, Any] = {
    "scansExamined": 2016,
    "temperature": {"positiveDecodedMinima": 1904, "reportedZeroMinimum": 1904},
    "power": {"positiveDecodedMinima": 1947, "reportedZeroMinimum": 1947},
    "area": {"positiveDecodedMinima": 1904, "reportedZeroMinimum": 1858, "reportedMinusNine": 46},
}


def discover_range(
    contract: FireContract,
    *,
    start: datetime,
    end: datetime,
    lister: Callable[..., Any] | None = None,
) -> list[ObjectInfo]:
    from ingest.fire.discovery import list_prefix

    list_fn = lister if lister is not None else list_prefix
    cursor = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    end_hour = end.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    seen: dict[str, ObjectInfo] = {}
    while cursor <= end_hour:
        for obj in list_fn(contract, hourly_prefix(cursor, contract)):
            seen[obj.key] = obj
        cursor += timedelta(hours=1)
    return [seen[key] for key in sorted(seen)]


def _load_resume_rows(resume_path: Path | None, interpretation_id: str) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Return completed rows and keys whose last recorded attempt errored.

    Later lines win, so a retried key supersedes its earlier error row.
    """
    rows: dict[str, dict[str, Any]] = {}
    retry_keys: set[str] = set()
    if resume_path is None or not resume_path.is_file():
        return rows, retry_keys
    for line in resume_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("interpretationId") == interpretation_id and isinstance(row.get("key"), str):
            if row.get("error"):
                rows.pop(row["key"], None)
                retry_keys.add(row["key"])
            else:
                rows[row["key"]] = row
                retry_keys.discard(row["key"])
    return rows, retry_keys


def _fraction_or_none(value: Fraction | None) -> str | None:
    return format_fraction(value) if value is not None else None


def _audit_object(
    obj: ObjectInfo,
    contract: FireContract,
    *,
    cache_dir: Path,
    git_revision: str,
    downloader: Callable[..., tuple[Path, str]] | None,
    force_download: bool = False,
) -> dict[str, Any]:
    destination = cache_dir / Path(obj.key).name
    cache_dir.mkdir(parents=True, exist_ok=True)
    if force_download and destination.is_file():
        destination.unlink()
    if not force_download and destination.is_file() and obj.size and destination.stat().st_size == obj.size:
        path = destination
    else:
        download_fn = downloader or (lambda url, dest, contract_arg: download_object(url, dest, contract_arg))
        path, _digest = download_fn(obj.url, destination, contract)
    outcome = audit_path(path, source_url=obj.url, contract=contract, git_revision=git_revision)
    observation = outcome.observation
    quantities: dict[str, Any] = {}
    for name in contract.policy.quantities:
        recomputed_minimum = outcome.validation.recomputed[name].minimum
        reported_minimum = observation.reported[name].minimum
        quantities[name] = {
            "recomputedMinimum": _fraction_or_none(recomputed_minimum),
            "reportedMinimum": _fraction_or_none(reported_minimum),
            "reportedMinimumRaw": observation.reported[name].minimum_raw,
            "reportedMinimumMissing": reported_minimum is None,
            "decodedMinimumPositive": bool(recomputed_minimum is not None and recomputed_minimum > 0),
            "reportedMinimumZero": bool(reported_minimum == 0),
            "reportedMinimumMinusNine": bool(reported_minimum == -9),
        }
    return {
        "key": obj.key,
        "interpretationId": contract.policy.policy_id,
        "url": obj.url,
        "sha256": observation.sha256,
        "scanStart": observation.scan_start,
        "quantities": quantities,
        "verification": {name: result.status for name, result in outcome.consistency.items()},
    }


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"scansExamined": len(rows), "failures": sum(1 for row in rows if row.get("error"))}
    for quantity in ("temperature", "power", "area"):
        positive = [
            row
            for row in rows
            if isinstance(row.get("quantities"), dict)
            and isinstance(row["quantities"].get(quantity), dict)
            and row["quantities"][quantity].get("decodedMinimumPositive")
        ]
        entry: dict[str, Any] = {
            "positiveDecodedMinima": len(positive),
            "reportedZeroMinimum": sum(1 for row in positive if row["quantities"][quantity].get("reportedMinimumZero")),
            "missingMinimum": sum(1 for row in positive if row["quantities"][quantity].get("reportedMinimumMissing")),
        }
        if quantity == "area":
            entry["reportedMinusNine"] = sum(1 for row in positive if row["quantities"][quantity].get("reportedMinimumMinusNine"))
            entry["reportedOther"] = len(positive) - entry["reportedZeroMinimum"] - entry["reportedMinusNine"] - entry["missingMinimum"]
        summary[quantity] = entry
    return summary


def backfill_range(
    contract: FireContract,
    *,
    start: datetime,
    end: datetime,
    cache_dir: Path,
    git_revision: str,
    max_scans: int | None = None,
    resume_path: Path | None = None,
    lister: Callable[..., Any] | None = None,
    downloader: Callable[..., tuple[Path, str]] | None = None,
) -> dict[str, Any]:
    """Audit every discovered scan in [start, end], resumably, with a report."""
    objects = discover_range(contract, start=start, end=end, lister=lister)

    # discover_range walks whole hours; drop objects outside the exact range.
    def _in_range(obj: ObjectInfo) -> bool:
        started = scan_start_from_key(obj.key)
        if started is None:
            return True
        return start.astimezone(UTC) <= started <= end.astimezone(UTC)

    objects = [obj for obj in objects if _in_range(obj)]
    rows_by_key, retry_keys = _load_resume_rows(resume_path, contract.policy.policy_id)
    if resume_path is not None:
        resume_path.parent.mkdir(parents=True, exist_ok=True)
    resume_handle = resume_path.open("a", encoding="utf-8") if resume_path is not None else None
    try:
        processed_new = 0
        for obj in objects:
            if obj.key in rows_by_key:
                continue
            if max_scans is not None and processed_new >= max_scans:
                break
            try:
                row = _audit_object(
                    obj,
                    contract,
                    cache_dir=cache_dir,
                    git_revision=git_revision,
                    downloader=downloader,
                    force_download=obj.key in retry_keys,
                )
            except Exception as error:  # noqa: BLE001 - record and continue the sweep
                row = {
                    "key": obj.key,
                    "interpretationId": contract.policy.policy_id,
                    "url": obj.url,
                    "sha256": None,
                    "scanStart": None,
                    "quantities": {},
                    "verification": {},
                    "error": str(error)[:500],
                }
            rows_by_key[obj.key] = row
            if resume_handle is not None:
                resume_handle.write(json.dumps(row, sort_keys=True) + "\n")
                resume_handle.flush()
            processed_new += 1
    finally:
        if resume_handle is not None:
            resume_handle.close()
    rows = [rows_by_key[obj.key] for obj in objects if obj.key in rows_by_key]
    return {
        "kind": "fire-backfill-report",
        "schemaVersion": 1,
        "interpretationId": contract.policy.policy_id,
        "range": {
            "start": start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "end": end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        },
        "discovered": len(objects),
        "summary": summarize_rows(rows),
        "historicalReference": REFERENCE_COUNTS,
        "rows": rows,
    }
