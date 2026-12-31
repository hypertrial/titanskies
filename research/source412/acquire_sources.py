"""Acquire pinned Source 412 provider bytes into private, bounded storage.

A verified digest identifies bytes, not historical transfer provenance or a finding.
Each attempt has an immutable private receipt. No downloaded archive is extracted.
"""

import argparse
import concurrent.futures
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import bettong_inventory as inventory

HOSTS = {
    "GDAS": "data.gdex.ucar.edu",
    "GFS": "noaa-gfs-bdp-pds.s3.amazonaws.com",
    "GHCNh": "noaa-ghcnh-pds.s3.amazonaws.com",
    "IFS": "storage.googleapis.com",
    "JMA": "www.data.jma.go.jp",
    "Latvia": "data.gov.lv",
    "Latvia-stations": "data.gov.lv",
    "SSOD-Osaka": "www.ncei.noaa.gov",
    "SSOD-global": "www.ncei.noaa.gov",
}
PRIORITY = ("SSOD-Osaka", "Latvia", "Latvia-stations", "JMA", "GFS", "IFS", "SSOD-global", "GHCNh", "GDAS")
CAP = 18_000_000_000
FREE_FLOOR = 25_000_000_000
MAX_OBJECT = 8 * 1024**3
MARGIN = 1024**2
PART_BYTES = 64 * 1024**2
CHUNK = 1024**2
TIMEOUT = 30
OBJECT_DEADLINE = 3600
RETRIES = 3
RANGE = re.compile(r"bytes=(\d+)-(\d+)\Z")
CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)\Z")
HEADERS = {"content-type", "content-length", "content-range", "last-modified", "etag", "date"}


class AcquisitionError(ValueError):
    """An acquisition boundary failed."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_https(request, timeout):
    """Open an HTTPS request without following redirects."""
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)


def now():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _atomic_json(path, value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
    temporary = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_dir(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _directory(path):
    """Create and verify a private directory with no symlink at this component."""
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise AcquisitionError("private directory required")


def _prepare(root, path):
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise AcquisitionError("path outside root") from exc
    current = root
    for part in relative.parts:
        if part in ("", ".", ".."):
            raise AcquisitionError("invalid path")
        current = current / part
        _directory(current)


def _regular_digest(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise AcquisitionError("invalid existing file")
        digest = hashlib.sha256()
        size = 0
        while chunk := stream.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
        after = os.fstat(stream.fileno())
        if not os.path.samestat(info, path.lstat()) or after.st_size != info.st_size or after.st_mtime_ns != info.st_mtime_ns:
            raise AcquisitionError("existing file changed")
        return size, digest.hexdigest()


def _url(row):
    source = row["source"]
    if source not in HOSTS:
        raise AcquisitionError("unknown source")
    url = ("https://data.gdex.ucar.edu/" + row["locator"]) if source == "GDAS" else row["locator"]
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.hostname != HOSTS[source]
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
        or parts.fragment
    ):
        raise AcquisitionError("unapproved provider URL")
    return url


def _range(row):
    detail = row["detail"]
    if row["source"] not in ("GFS", "IFS"):
        return None
    found = RANGE.fullmatch(detail)
    if not found:
        raise AcquisitionError("invalid range")
    first, last = map(int, found.groups())
    if first > last or last - first + 1 != int(row["bytes"]):
        raise AcquisitionError("range length mismatch")
    return first, last


def _validate_response(response, requested):
    status = response.status
    if requested is None:
        if status != 200:
            raise AcquisitionError("unexpected HTTP status")
    else:
        if status != 206:
            raise AcquisitionError("range status mismatch")
        match = CONTENT_RANGE.fullmatch(response.headers.get("Content-Range", ""))
        if not match or tuple(map(int, match.groups()[:2])) != requested or int(match.group(3)) <= requested[1]:
            raise AcquisitionError("content range mismatch")
    encoding = response.headers.get("Content-Encoding", "identity").lower()
    if encoding not in ("", "identity"):
        raise AcquisitionError("encoded response unsupported")
    return {key.lower(): str(value)[:4096] for key, value in response.headers.items() if key.lower() in HEADERS}


class Budget:
    """Persist reservations before work, charging uncertain interrupted work in full."""

    def __init__(self, path, root):
        self.path, self.root = path, root
        self.lock = threading.Lock()
        self.storage = 0
        self.state = {"schema": "source412.acquisition-budget/1", "charged": 0, "pending": {}}
        if path.exists():
            if path.is_symlink():
                raise AcquisitionError("invalid budget")
            self.state = json.loads(path.read_text(encoding="utf-8"))
            if set(self.state) != {"schema", "charged", "pending"} or self.state["schema"] != "source412.acquisition-budget/1":
                raise AcquisitionError("invalid budget")
            if type(self.state["charged"]) is not int or self.state["charged"] < 0 or not isinstance(self.state["pending"], dict):
                raise AcquisitionError("invalid budget")
            for reservation in self.state["pending"].values():
                if type(reservation) is not int or reservation < 0:
                    raise AcquisitionError("invalid reservation")
                self.state["charged"] += reservation
            self.state["pending"] = {}
        _atomic_json(self.path, self.state)

    def reserve(self, key, amount):
        with self.lock:
            reserved = sum(self.state["pending"].values())
            if amount <= 0 or self.state["charged"] + reserved + amount > CAP:
                raise AcquisitionError("acquisition cap exceeded")
            if shutil.disk_usage(self.root).free < FREE_FLOOR + reserved + self.storage + amount:
                raise AcquisitionError("insufficient free disk")
            self.state["pending"][key] = amount
            _atomic_json(self.path, self.state)

    def reserve_storage(self, amount):
        """Reserve disk for assembly without charging it as a new transfer."""
        with self.lock:
            if amount <= 0 or shutil.disk_usage(self.root).free < FREE_FLOOR + sum(self.state["pending"].values()) + self.storage + amount:
                raise AcquisitionError("insufficient free disk for assembly")
            self.storage += amount

    def release_storage(self, amount):
        with self.lock:
            self.storage -= amount

    def finish(self, key, used):
        with self.lock:
            amount = self.state["pending"][key]
            if type(used) is not int or used < 0 or used > amount:
                raise AcquisitionError("invalid usage")
            self.state["charged"] += used
            del self.state["pending"][key]
            _atomic_json(self.path, self.state)


def _attempt(row, destination, attempts, budget, transport, part=None):
    source, filename = row["source"], row["file"]
    full_size = int(row["bytes"])
    if full_size <= 0 or full_size > MAX_OBJECT or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
        raise AcquisitionError("invalid ledger record")
    size = part[1] - part[0] + 1 if part else full_size
    url, selected_range = _url(row), part if part else _range(row)
    attempt = uuid.uuid4().hex
    temporary = attempts / (attempt + ".part")
    receipt_path = attempts / (attempt + ".json")
    maximum = size if part else min(MAX_OBJECT, size + MARGIN)
    budget.reserve(attempt, maximum + 1)
    started = now()
    receipt = {
        "schema": "source412.acquisition-attempt/1",
        "id": attempt,
        "source": source,
        "file": filename,
        "started": started,
        "expected_bytes": size,
        "expected_sha256": None if part else row["sha256"],
        "range": f"bytes={part[0]}-{part[1]}" if part else (row["detail"] if selected_range else None),
        "ledger_sha256": inventory.LEDGER_SHA256,
        "provider_url": url,
        "headers": {},
        "status": "error",
        "actual_bytes": 0,
        "actual_sha256": hashlib.sha256(b"").hexdigest(),
    }
    if part:
        receipt.update(full_bytes=full_size, full_sha256=row["sha256"])
    received = 0
    transferred = 0
    deadline = time.monotonic() + OBJECT_DEADLINE
    hasher = hashlib.sha256()
    retryable = False
    try:
        headers = {"Accept-Encoding": "identity", "User-Agent": "TitanSkies-source412/1"}
        if selected_range:
            headers["Range"] = receipt["range"]
        request = urllib.request.Request(url, headers=headers)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as output:
            with transport(request, TIMEOUT) as response:
                receipt["http_status"] = response.status
                receipt["headers"] = _validate_response(response, selected_range)
                if part and int(CONTENT_RANGE.fullmatch(receipt["headers"]["content-range"]).group(3)) != full_size:
                    raise AcquisitionError("content range total mismatch")
                while True:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("object deadline reached")
                    interrupted = None
                    requested = min(CHUNK, maximum - transferred + 1)
                    try:
                        chunk = response.read(requested)
                    except http.client.IncompleteRead as exc:
                        chunk = exc.partial
                        interrupted = exc
                    except Exception:
                        # A buffered read can consume payload before raising without
                        # reporting how much. Charge the full requested amount.
                        transferred += requested
                        raise
                    if not isinstance(chunk, bytes):
                        raise AcquisitionError("invalid response bytes")
                    # A chunked HTTP read can wrap an inner IncompleteRead.
                    # Its outer partial omits bytes consumed in the last chunk.
                    uncertain = interrupted is not None and interrupted.__cause__ is not None
                    transferred += requested if uncertain else len(chunk)
                    if received + len(chunk) > maximum:
                        raise AcquisitionError("response exceeds object limit") from interrupted
                    if chunk:
                        if output.write(chunk) != len(chunk):
                            raise OSError("short write")
                        hasher.update(chunk)
                        received += len(chunk)
                    if interrupted is not None:
                        raise interrupted
                    if not chunk:
                        break
                declared = response.headers.get("Content-Length")
                if declared is not None and (not declared.isascii() or not declared.isdigit() or int(declared) != received):
                    raise AcquisitionError("content length mismatch")
                if selected_range and received != selected_range[1] - selected_range[0] + 1:
                    raise AcquisitionError("range length mismatch")
                output.flush()
                os.fsync(output.fileno())
        if received != size or (not part and hasher.hexdigest() != row["sha256"]):
            receipt["status"] = "mismatch"
        else:
            try:
                os.link(temporary, destination, follow_symlinks=False)
            except FileExistsError as exc:
                raise AcquisitionError("destination unexpectedly exists") from exc
            _sync_dir(destination.parent)
            temporary.unlink()
            _sync_dir(attempts)
            receipt["status"] = "part_verified" if part else "verified"
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, http.client.HTTPException) as exc:
        retryable = isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)) and not isinstance(
            exc, urllib.error.HTTPError
        )
        if isinstance(exc, urllib.error.HTTPError):
            receipt["http_status"] = exc.code
            retryable = exc.code in (408, 429, 500, 502, 503, 504)
        receipt["error"] = type(exc).__name__
    except AcquisitionError as exc:
        receipt["error"] = str(exc)
    finally:
        receipt["finished"] = now()
        if temporary.exists():
            fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            _sync_dir(attempts)
            receipt["quarantine"] = temporary.name
            receipt["actual_bytes"], receipt["actual_sha256"] = _regular_digest(temporary)
        else:
            receipt["actual_bytes"] = received
            receipt["actual_sha256"] = hasher.hexdigest()
        _atomic_json(receipt_path, receipt)
        budget.finish(attempt, transferred)
    return {"source": source, "file": filename, "status": receipt["status"], "receipt": str(receipt_path)}, retryable


def _read_private_receipt(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_nlink != 1
            or info.st_mode & 0o077
            or info.st_size > 65536
        ):
            raise AcquisitionError("invalid receipt")
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
        if len(raw) != info.st_size or not os.path.samestat(info, path.lstat()) or info.st_mtime_ns != after.st_mtime_ns:
            raise AcquisitionError("receipt changed")
    item = json.loads(raw)
    if not isinstance(item, dict) or item.get("id") != path.stem or item.get("schema") != "source412.acquisition-attempt/1":
        raise AcquisitionError("invalid receipt identity")
    return item


def _part_receipt(path, row, first, last):
    item = _read_private_receipt(path)
    headers = item.get("headers")
    expected_range = f"bytes={first}-{last}"
    content_range = headers.get("content-range", "") if isinstance(headers, dict) else ""
    if (
        item.get("status") != "part_verified"
        or item.get("ledger_sha256") != inventory.LEDGER_SHA256
        or item.get("provider_url") != _url(row)
        or item.get("source") != row["source"]
        or item.get("file") != row["file"]
        or item.get("range") != expected_range
        or item.get("full_bytes") != int(row["bytes"])
        or item.get("full_sha256") != row["sha256"]
        or item.get("http_status") != 206
        or content_range != f"bytes {first}-{last}/{int(row['bytes'])}"
        or item.get("actual_bytes") != last - first + 1
        or item.get("expected_bytes") != last - first + 1
        or not isinstance(item.get("actual_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", item["actual_sha256"])
    ):
        raise AcquisitionError("invalid part receipt")
    declared = headers.get("content-length")
    if declared is not None and (
        not isinstance(declared, str) or not declared.isascii() or not declared.isdigit() or int(declared) != last - first + 1
    ):
        raise AcquisitionError("invalid part length receipt")
    return item


def _prior_parts(attempts, row):
    found = {}
    for path in attempts.glob("*.json"):
        try:
            item = _read_private_receipt(path)
            if item.get("status") != "part_verified" or not isinstance(item.get("range"), str):
                continue
            match = RANGE.fullmatch(item["range"])
            if not match:
                continue
            first, last = map(int, match.groups())
            _part_receipt(path, row, first, last)
            found[(first, last)] = path
        except (AcquisitionError, OSError, ValueError, TypeError, KeyError):
            continue
    return found


def _assembly_receipt(item, attempts):
    """Check every original part receipt and contiguous full-object coverage."""
    if item.get("method") != "range_assembly" or item.get("http_status") is not None or item.get("range") is not None:
        return False
    parts = item.get("parts")
    if not isinstance(parts, list) or not parts:
        return False
    row = {
        "source": item["source"],
        "file": item["file"],
        "bytes": item["expected_bytes"],
        "sha256": item["expected_sha256"],
        "locator": item["provider_url"],
    }
    cursor = 0
    for entry in parts:
        if not isinstance(entry, dict) or set(entry) != {"first", "last", "receipt", "sha256"}:
            return False
        first, last = entry["first"], entry["last"]
        if type(first) is not int or type(last) is not int or first != cursor or last < first:
            return False
        name = entry["receipt"]
        if not isinstance(name, str) or not re.fullmatch(r"[0-9a-f]{32}\.json", name):
            return False
        prior = _part_receipt(attempts / name, row, first, last)
        if prior["actual_sha256"] != entry["sha256"]:
            return False
        cursor = last + 1
    return cursor == int(row["bytes"])


def _previous_receipts(attempts):
    """Index fully committed acquisition receipts, ignoring partial journal entries."""
    records = {}
    for path in attempts.glob("*.json"):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or info.st_nlink != 1
                    or info.st_mode & 0o077
                    or info.st_size > 65536
                ):
                    continue
                raw = stream.read(65537)
                after = os.fstat(stream.fileno())
                if len(raw) != info.st_size or not os.path.samestat(info, path.lstat()) or info.st_mtime_ns != after.st_mtime_ns:
                    continue
            item = json.loads(raw)
            headers = item.get("headers")
            selected_range = item.get("range")
            if not isinstance(headers, dict):
                continue
            assembled = item.get("method") == "range_assembly"
            if assembled and not _assembly_receipt(item, attempts):
                continue
            expected_status = None if assembled else (206 if selected_range is not None else 200)
            if selected_range is not None:
                requested = RANGE.fullmatch(selected_range)
                actual = CONTENT_RANGE.fullmatch(headers.get("content-range", ""))
                if (
                    not requested
                    or not actual
                    or requested.groups() != actual.groups()[:2]
                    or int(actual.group(3)) <= int(requested.group(2))
                    or int(requested.group(2)) - int(requested.group(1)) + 1 != item.get("actual_bytes")
                ):
                    continue
            length = headers.get("content-length")
            if length is not None and (
                not isinstance(length, str) or not length.isascii() or not length.isdigit() or int(length) != item.get("actual_bytes")
            ):
                continue
            if (
                item.get("schema") == "source412.acquisition-attempt/1"
                and item.get("id") == path.stem
                and item.get("status") == "verified"
                and item.get("http_status") == expected_status
                and item.get("ledger_sha256") == inventory.LEDGER_SHA256
                and item.get("actual_bytes") == item.get("expected_bytes")
                and item.get("actual_sha256") == item.get("expected_sha256")
            ):
                key = (item["source"], item["file"], item["actual_bytes"], item["actual_sha256"], item["provider_url"], selected_range)
                records[key] = str(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return records


def _acquire_archive(root, row, destination, attempts, budget, transport):
    """Fetch independently receipted ranges and verify the assembled ledger object."""
    size = int(row["bytes"])
    if size <= 0 or size > MAX_OBJECT or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
        raise AcquisitionError("invalid ledger record")
    if type(PART_BYTES) is not int or PART_BYTES <= 0:
        raise AcquisitionError("invalid part size")
    _url(row)
    part_dir = root / "parts" / row["source"] / row["file"]
    _prepare(root, part_dir)
    prior = _prior_parts(attempts, row)
    entries = []
    for first in range(0, size, PART_BYTES):
        last = min(first + PART_BYTES, size) - 1
        part_path = part_dir / f"{first}-{last}.part"
        if part_path.exists() or part_path.is_symlink():
            receipt_path = prior.get((first, last))
            if receipt_path is None:
                raise AcquisitionError("existing part lacks acquisition receipt")
            item = _part_receipt(receipt_path, row, first, last)
            if _regular_digest(part_path) != (last - first + 1, item["actual_sha256"]):
                raise AcquisitionError("existing part mismatch")
        else:
            for attempt in range(RETRIES):
                result, retryable = _attempt(row, part_path, attempts, budget, transport, (first, last))
                if result["status"] == "part_verified":
                    break
                if not retryable or attempt == RETRIES - 1:
                    return result
                time.sleep(min(2**attempt, 4))
            receipt_path = Path(result["receipt"])
            item = _part_receipt(receipt_path, row, first, last)
        entries.append({"first": first, "last": last, "receipt": receipt_path.name, "sha256": item["actual_sha256"]})

    budget.reserve_storage(size)
    attempt = uuid.uuid4().hex
    temporary = attempts / (attempt + ".part")
    receipt_path = attempts / (attempt + ".json")
    started = now()
    receipt = {
        "schema": "source412.acquisition-attempt/1",
        "id": attempt,
        "source": row["source"],
        "file": row["file"],
        "started": started,
        "expected_bytes": size,
        "expected_sha256": row["sha256"],
        "ledger_sha256": inventory.LEDGER_SHA256,
        "provider_url": _url(row),
        "method": "range_assembly",
        "http_status": None,
        "range": None,
        "headers": {},
        "parts": entries,
        "status": "error",
    }
    received = 0
    hasher = hashlib.sha256()
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as output:
            for entry in entries:
                first, last = entry["first"], entry["last"]
                part_path = part_dir / f"{first}-{last}.part"
                item = _part_receipt(attempts / entry["receipt"], row, first, last)
                if _regular_digest(part_path) != (last - first + 1, item["actual_sha256"]):
                    raise AcquisitionError("part changed before assembly")
                part_fd = os.open(part_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(part_fd, "rb") as source:
                    before = os.fstat(source.fileno())
                    while chunk := source.read(CHUNK):
                        received += len(chunk)
                        if received > size:
                            raise AcquisitionError("assembly exceeds expected size")
                        output.write(chunk)
                        hasher.update(chunk)
                    after = os.fstat(source.fileno())
                    if not os.path.samestat(before, part_path.lstat()) or after.st_mtime_ns != before.st_mtime_ns:
                        raise AcquisitionError("part changed during assembly")
            output.flush()
            os.fsync(output.fileno())
        if received != size or hasher.hexdigest() != row["sha256"]:
            receipt["status"] = "mismatch"
        else:
            os.link(temporary, destination, follow_symlinks=False)
            _sync_dir(destination.parent)
            temporary.unlink()
            _sync_dir(attempts)
            receipt["status"] = "verified"
    except (AcquisitionError, OSError) as exc:
        receipt["error"] = str(exc)
    finally:
        receipt["actual_bytes"] = received
        receipt["actual_sha256"] = hasher.hexdigest()
        receipt["finished"] = now()
        if temporary.exists():
            fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            _sync_dir(attempts)
            receipt["quarantine"] = temporary.name
        _atomic_json(receipt_path, receipt)
        budget.release_storage(size)
    return {"source": row["source"], "file": row["file"], "status": receipt["status"], "receipt": str(receipt_path)}


def acquire(root, ledger, sources=None, workers=1, transport=None):
    """Acquire the selected ledger records, returning a status for each record."""
    root, ledger = Path(root), Path(ledger)
    if not root.is_absolute() or not ledger.is_absolute() or root.resolve(strict=True) != root:
        raise AcquisitionError("root and ledger must be canonical absolute paths")
    _directory(root)
    if type(workers) is not int or not 1 <= workers <= 4:
        raise AcquisitionError("workers must be between 1 and 4")
    rows = inventory.load_ledger(ledger)
    if sources is not None and (not sources or set(sources) - set(HOSTS)):
        raise AcquisitionError("unknown or empty source selection")
    selected = [row for row in rows if sources is None or row["source"] in sources]
    selected.sort(key=lambda row: (PRIORITY.index(row["source"]), row["file"]))
    _prepare(root, root / "attempts")
    lock_path = root / ".acquisition.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget = Budget(root / "budget.json", root)
        previous_receipts = _previous_receipts(root / "attempts")

        def process(row):
            try:
                destination = inventory.source_path(row, root / "titanskies-data", root / "output/source412-impact/raw")
                _prepare(root, destination.parent)
                if destination.exists() or destination.is_symlink():
                    actual = _regular_digest(destination)
                    if actual != (int(row["bytes"]), row["sha256"]):
                        raise AcquisitionError("existing destination mismatch")
                    selected_range = row["detail"] if _range(row) else None
                    receipt_key = (row["source"], row["file"], *actual, _url(row), selected_range)
                    if receipt_key not in previous_receipts:
                        raise AcquisitionError("existing destination lacks acquisition receipt")
                    return {"source": row["source"], "file": row["file"], "status": "reused", "receipt": previous_receipts[receipt_key]}
                if row["source"] == "GHCNh" and row["file"].endswith(".tar.gz"):
                    return _acquire_archive(root, row, destination, root / "attempts", budget, transport or open_https)
                for attempt in range(RETRIES):
                    result, retryable = _attempt(row, destination, root / "attempts", budget, transport or open_https)
                    if not retryable or attempt == RETRIES - 1:
                        return result
                    time.sleep(min(2**attempt, 4))
            except (AcquisitionError, OSError, ValueError) as exc:
                return {"source": row["source"], "file": row["file"], "status": "error", "error": str(exc), "receipt": None}

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(process, selected))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--source", action="append", choices=sorted(HOSTS))
    args = parser.parse_args()
    try:
        results = acquire(args.root, args.ledger, args.source, args.workers)
    except (AcquisitionError, OSError, ValueError) as exc:
        parser.exit(2, f"acquisition failed: {exc}\n")
    print(json.dumps(results, sort_keys=True))
    return int(any(row["status"] not in ("verified", "reused") for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
