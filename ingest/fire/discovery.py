from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from xml.etree import ElementTree

from ingest.fire.download import object_url
from ingest.fire.policies import FireContract
from ingest.http import fetch

_S3_NAMESPACE = "{http://s3.amazonaws.com/doc/2006-03-01/}"


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size: int
    etag: str
    last_modified: str
    url: str


def hourly_prefix(moment: datetime, contract: FireContract) -> str:
    utc = moment.astimezone(UTC)
    day_of_year = int(utc.strftime("%j"))
    return f"{contract.object_prefix}/{utc.year:04d}/{day_of_year:03d}/{utc.hour:02d}/"


def _text(element: ElementTree.Element, tag: str) -> str:
    found = element.find(f"{_S3_NAMESPACE}{tag}")
    return found.text.strip() if found is not None and found.text else ""


def parse_list_page(xml_bytes: bytes, contract: FireContract) -> tuple[list[ObjectInfo], str | None, bool]:
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as error:
        raise ValueError(f"invalid S3 listing response: {error}") from error
    objects: list[ObjectInfo] = []
    for contents in root.findall(f"{_S3_NAMESPACE}Contents"):
        key = _text(contents, "Key")
        if not key:
            continue
        size_text = _text(contents, "Size")
        objects.append(
            ObjectInfo(
                key=key,
                size=int(size_text) if size_text else 0,
                etag=_text(contents, "ETag"),
                last_modified=_text(contents, "LastModified"),
                url=object_url(contract, key),
            )
        )
    truncated = _text(root, "IsTruncated").lower() == "true"
    token = _text(root, "NextContinuationToken") or None
    return objects, token, truncated


def list_prefix(contract: FireContract, prefix: str, *, timeout_seconds: int = 60, retries: int = 1) -> Iterator[ObjectInfo]:
    """Yield every object under `prefix`, following S3 continuation tokens."""
    token: str | None = None
    while True:
        params: dict[str, Any] = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        data = fetch(
            contract.list_url,
            hosts=frozenset({contract.host}),
            params=params,
            timeout=timeout_seconds,
            retries=retries,
            max_bytes=16 * 1024 * 1024,
        )
        objects, next_token, truncated = parse_list_page(data, contract)
        yield from objects
        if not truncated:
            return
        if not next_token:
            raise ValueError("truncated S3 listing without continuation token")
        token = next_token


def discover_window(
    contract: FireContract,
    *,
    now: datetime,
    lookback_hours: int,
    lister: Any = None,
) -> list[ObjectInfo]:
    """Discover FDCC objects for every hour in [now-lookback, now]."""
    list_fn = lister if lister is not None else list_prefix
    start = now.astimezone(UTC) - timedelta(hours=lookback_hours)
    prefixes: list[str] = []
    cursor = start.replace(minute=0, second=0, microsecond=0)
    end_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    while cursor <= end_hour:
        prefixes.append(hourly_prefix(cursor, contract))
        cursor += timedelta(hours=1)
    seen: dict[str, ObjectInfo] = {}
    for prefix in prefixes:
        for obj in list_fn(contract, prefix):
            seen[obj.key] = obj
    return [seen[key] for key in sorted(seen)]
