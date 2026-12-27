"""Compare provider-check receipts with the pinned Source 412 retrieval ledger offline."""

import hashlib
import json
import sys
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import bettong_inventory

ROOT = Path(__file__).resolve().parents[3]


def pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out


def read_stream(path):
    raw = path.read_bytes()
    if not raw or not raw.endswith(b"\n"):
        raise ValueError("empty or truncated receipt stream")
    records = [json.loads(line, object_pairs_hook=pairs) for line in raw.splitlines()]
    if any(not isinstance(r, dict) for r in records):
        raise ValueError("receipt is not an object")
    return records, hashlib.sha256(raw).hexdigest()


def timestamp(value, http=False):
    try:
        d = parsedate_to_datetime(value) if http else datetime.fromisoformat(value)
        if d.tzinfo is None or d.utcoffset() is None:
            raise ValueError("missing timezone")
        return d.astimezone(UTC)
    except (TypeError, ValueError, OverflowError) as e:
        raise ValueError("invalid receipt time") from e


def validate(gdex, noaa, ledger):
    expected_g = {r["file"][:8]: r for r in ledger if r["source"] == "GDAS"}
    expected_n = {r["locator"]: r for r in ledger if r["source"] == "GHCNh"}
    if len(expected_g) != 266 or len(expected_n) != 2:
        raise ValueError("ledger scope mismatch")
    if sum(r["detail"].endswith(", reused") for r in expected_g.values()) != 108:
        raise ValueError("reused archive count mismatch")
    seen = set()
    for r in gdex:
        day = r.get("day")
        if day not in expected_g or day in seen:
            raise ValueError("unknown or duplicate GDAS identity")
        seen.add(day)
        e = expected_g[day]
        if (
            r.get("url") != "https://data.gdex.ucar.edu/" + e["locator"]
            or r.get("detail") != e["detail"]
            or type(r.get("length")) is not int
            or r["length"] != int(e["bytes"])
            or type(r.get("received")) is not int
            or r["received"] != int(e["bytes"])
            or r.get("expected") != e["sha256"]
            or r.get("actual") != e["sha256"]
            or r.get("matched") is not True
            or type(r.get("status")) is not int
            or r["status"] != 200
            or "error" in r
        ):
            raise ValueError("GDAS receipt mismatch")
        if timestamp(r.get("start")) > timestamp(r.get("end")):
            raise ValueError("GDAS time order")
        timestamp(r.get("server_date"), http=True)
    if seen != set(expected_g):
        raise ValueError("missing GDAS receipts")
    seen = set()
    for r in noaa:
        url = r.get("url")
        if url not in expected_n or url in seen:
            raise ValueError("unknown or duplicate NOAA identity")
        seen.add(url)
        e = expected_n[url]
        if (
            type(r.get("expected_size")) is not int
            or r["expected_size"] != int(e["bytes"])
            or type(r.get("received")) is not int
            or r["received"] != int(e["bytes"])
            or r.get("expected") != e["sha256"]
            or r.get("actual") != e["sha256"]
            or r.get("matched") is not True
            or "error" in r
        ):
            raise ValueError("NOAA receipt mismatch")
        timestamp(r.get("start"))
        timestamp(r.get("date"), http=True)
    if seen != set(expected_n):
        raise ValueError("missing NOAA receipts")


def reconcile_timeouts(original, retries):
    """Only transport timeouts without a completed digest can be retried."""
    by_day = {row["day"]: row for row in original}
    if len(by_day) != len(original):
        raise ValueError("duplicate original receipt")
    for result in retries:
        first = by_day[result["day"]]
        if (first.get("matched") is not False or first.get("error") != "The read operation timed out"
                or "actual" in first or "received" in first or result.get("matched") is not True
                or timestamp(first["start"]) > timestamp(first["end"])
                or timestamp(first["end"]) > timestamp(result["start"])
                or any(first[k] != result[k] for k in ("day", "url", "detail", "length", "expected"))):
            raise ValueError("invalid timeout retry")
        by_day[result["day"]] = result
    return list(by_day.values())


def main():
    gdex, gdex_hash = read_stream(ROOT / "output/bettong-412-02/gdex01.jsonl")
    noaa, noaa_hash = read_stream(ROOT / "output/bettong-412-02/noaa01.jsonl")
    retry_hashes = []
    for path in sys.argv[1:]:
        retries, pin = read_stream(Path(path))
        if not retries:
            raise ValueError("empty retry")
        gdex = reconcile_timeouts(gdex, retries)
        retry_hashes.append(pin)
    validate(gdex, noaa, bettong_inventory.load_ledger())
    print(
        json.dumps(
            {
                "scope": "Receipt comparison to pinned ledger: 266 GDAS including 108 reused and 2 GHCNh",
                "retry_sha256": retry_hashes,
                "gdex_receipt_sha256": gdex_hash,
                "noaa_receipt_sha256": noaa_hash,
                "ledger_sha256": bettong_inventory.LEDGER_SHA256,
                "limitations": (
                    "Receipts report later provider checks; historical GDAS transfer times and mirrors remain unresolved. "
                    "No publication or promotion authority is established."
                ),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
