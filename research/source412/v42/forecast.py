"""Read the complete September forecast frame from pinned range acquisitions.

The caller authenticates the retrieval ledger and each durable receipt before
calling this module. Decoder output still needs an independent point reader.
"""

import re
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from fractions import Fraction

from .rainfall import forecast_endpoint, forecast_panel, require, validate_range


def september_inputs(rows):
    """Derive the full frame independently of listed dates and forecast values."""
    first = date(2026, 8, 31)
    expected = {}
    for offset in range(30):
        init = first + timedelta(days=offset)
        for model in ("GFS", "IFS"):
            for lead in (24, 48):
                expected[model, f"{model.lower()}{init:%Y%m%d}-{lead}.grb"] = (model, init, lead)
    result = {}
    for row in rows:
        require(type(row) is dict and type(row.get("source")) is str and type(row.get("file")) is str, "forecast row")
        key = expected.get((row["source"], row["file"]))
        require(key is not None and key not in result, "unexpected or duplicated forecast")
        result[key] = row
    require(len(result) == len(expected), "missing forecast")
    return result


def validate_transfer(row, receipt, body):
    """Check receipt identity, range and length against the ledger and actual bytes."""
    require(type(row) is dict and type(receipt) is dict and type(body) is bytes, "transfer")
    require(all(type(row.get(k)) is str and row[k] for k in ("source", "file", "locator", "detail", "bytes", "sha256")), "ledger")
    headers = receipt.get("headers")
    require(type(headers) is dict and receipt.get("status") == "verified", "acquisition status")
    for source, field in (
        ("source", "source"),
        ("file", "file"),
        ("provider_url", "locator"),
        ("range", "detail"),
        ("actual_sha256", "sha256"),
        ("expected_sha256", "sha256"),
    ):
        require(receipt.get(source) == row[field], "receipt identity")
    require(type(receipt.get("http_status")) is int, "HTTP status")
    for field in ("actual_bytes", "expected_bytes"):
        require(type(receipt.get(field)) is int and receipt[field] == len(body), "receipt bytes")
    require(row["bytes"] == headers.get("content-length") == str(len(body)), "content length")
    bounds = re.fullmatch(r"bytes=([0-9]{1,20})-([0-9]{1,20})", row["detail"])
    content_range = headers.get("content-range")
    require(bounds and type(content_range) is str, "range syntax")
    total = content_range.rsplit("/", 1)[-1]
    require(re.fullmatch(r"[0-9]{1,20}", total), "object length")
    start, end = map(int, bounds.groups())
    require(row["detail"] == f"bytes={start}-{end}", "noncanonical range")
    validate_range(receipt["http_status"], content_range, body, start, end, int(total), row["sha256"])
    stamp = headers.get("last-modified")
    require(type(stamp) is str and len(stamp) == 29 and stamp.endswith(" GMT"), "missing modification date")
    try:
        modified = parsedate_to_datetime(stamp)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid modification date") from exc
    require(modified.tzinfo is UTC and format_datetime(modified, usegmt=True) == stamp, "modification date")
    return modified.astimezone(UTC)


def _check_accumulation(model, get):
    """Require the retained table editions and accumulation step semantics."""
    keys = (
        "tablesVersion",
        "localTablesVersion",
        "typeOfTimeIncrement",
        "indicatorOfUnitForTimeIncrement",
        "timeIncrement",
        "numberOfTimeRange",
        "numberOfMissingInStatisticalProcess",
        "typeOfStatisticalProcessing",
    )
    expected = {"GFS": (2, 1, 2, 255, 0, 1, 0, 1), "IFS": (32, 1, 2, 13, 450, 1, 0, 1)}
    require(tuple(get(k) for k in keys) == expected[model], "accumulation definition")


def read_endpoint(model, init, lead, modified, body):
    """Decode one complete GRIB2 accumulation. Retain native units before scaling."""
    import eccodes as ec

    require(
        20 <= len(body) <= 8 << 20
        and body[:4] == b"GRIB"
        and body[-4:] == b"7777"
        and body[7] == 2
        and int.from_bytes(body[8:16], "big") == len(body),
        "message framing",
    )
    require(model in ("GFS", "IFS") and type(init) is date and lead in (24, 48), "forecast key")
    require(
        isinstance(modified, datetime) and modified.tzinfo is not None and modified >= datetime.combine(init, datetime.min.time(), UTC),
        "message predates initialization",
    )
    offset = 16
    sections = (1, 3, 4, 5, 6, 7) if model == "GFS" else (1, 2, 3, 4, 5, 6, 7)
    for section in sections:
        require(offset + 5 <= len(body) - 4 and body[offset + 4] == section, "unexpected GRIB section")
        length = int.from_bytes(body[offset : offset + 4], "big")
        require(length >= 5 and offset + length <= len(body) - 4, "invalid GRIB section length")
        offset += length
    require(offset == len(body) - 4, "extra GRIB fields")
    handle = ec.codes_new_from_message(body)
    require(handle is not None, "GRIB handle")
    try:
        _check_accumulation(model, lambda k: ec.codes_get(handle, k))
        origin = 0 if model == "GFS" else 180
        expected = {
            "edition": 2,
            "productDefinitionTemplateNumber": 8,
            "numberOfDataPoints": 1440 * 721,
            "numberOfValues": 1440 * 721,
            "scanningMode": 0,
            "latitudeOfFirstGridPointInDegrees": 90,
            "latitudeOfLastGridPointInDegrees": -90,
            "longitudeOfFirstGridPointInDegrees": origin,
            "longitudeOfLastGridPointInDegrees": (origin - 0.25) % 360,
            "dataRepresentationTemplateNumber": 3 if model == "GFS" else 42,
        }
        require(all(ec.codes_get(handle, k) == v for k, v in expected.items()), "unexpected layout")
        keys = (
            "centre shortName units dataDate dataTime startStep endStep stepType typeOfLevel gridType Ni Nj "
            "iDirectionIncrementInDegrees jDirectionIncrementInDegrees validityDate validityTime numberOfMissing"
        ).split()
        meta = {k: ec.codes_get(handle, k) for k in keys}
        (point,) = ec.codes_grib_find_nearest(handle, 34.75, 135.5)
        index = (360 - 139) * 1440 + (542 - 4 * origin) % 1440
        require(point["index"] == index and point["distance"] == 0, "forecast grid index")
        meta.update(latitude=point["lat"], longitude=point["lon"], modified=modified, message_count=1)
        native = Fraction.from_float(point["value"])
        forecast_endpoint(meta, native, model, init, lead)
        return meta, native
    finally:
        ec.codes_release(handle)


def september_panel(rows, load):
    """Load each authorized row once. Preserve the exact native point and time."""
    by_key = september_inputs(rows)
    endpoints = {}
    evidence = {}
    for key, row in sorted(by_key.items()):
        receipt, body = load(row)
        modified = validate_transfer(row, receipt, body)
        meta, value = read_endpoint(*key, modified, body)
        endpoints[key] = (meta, value)
        evidence[row["file"]] = {"sha256": row["sha256"], "native": str(value), "modified": modified.isoformat()}
    panel = forecast_panel([date(2026, 9, i) for i in range(1, 31)], endpoints)
    return panel, evidence
