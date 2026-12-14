from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ingest.fire.policies import FireContract
from ingest.http import fetch

_SCAN_TIME_RE = re.compile(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})(\d)")
_CREATION_TIME_RE = re.compile(r"_c(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})(\d)")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def object_url(contract: FireContract, key: str) -> str:
    return f"{contract.archive_base_url}/{key.lstrip('/')}"


def _timestamp_from_match(match: re.Match[str]) -> datetime | None:
    year, day_of_year, hour, minute, second, tenths = (int(group) for group in match.groups())
    # Validate ranges instead of letting timedelta roll invalid fields over
    # into a plausible-looking wrong date.
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    max_day_of_year = 366 if leap else 365
    if not (1 <= day_of_year <= max_day_of_year and hour <= 23 and minute <= 59 and second <= 59):
        return None
    base = datetime(year, 1, 1, tzinfo=UTC)
    return base + timedelta(days=day_of_year - 1, hours=hour, minutes=minute, seconds=second, microseconds=tenths * 100000)


def scan_start_from_key(key: str) -> datetime | None:
    match = _SCAN_TIME_RE.search(key)
    return _timestamp_from_match(match) if match else None


def creation_from_key(key: str) -> datetime | None:
    match = _CREATION_TIME_RE.search(key)
    return _timestamp_from_match(match) if match else None


def download_object(
    url: str,
    destination: Path,
    contract: FireContract,
    *,
    expected_sha256: str | None = None,
    timeout_seconds: int | None = None,
    retries: int | None = None,
) -> tuple[Path, str]:
    """Download via the shared secure HTTP client; verify SHA-256 when given."""
    data = fetch(
        url,
        hosts=frozenset({contract.host}),
        timeout=contract.download_timeout_seconds if timeout_seconds is None else timeout_seconds,
        max_bytes=contract.max_download_bytes,
        retries=contract.max_retries if retries is None else retries,
    )
    digest = sha256_bytes(data)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError(f"SHA-256 mismatch for {url}: got {digest}, expected {expected_sha256}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(destination)
    return destination, digest
