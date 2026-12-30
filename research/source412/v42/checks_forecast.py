"""Synthetic controls for forecast transfer receipts and September coverage."""

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

import pytest
from research.source412.v42.forecast import september_inputs, validate_transfer


def example(model="GFS", init=date(2026, 8, 31), lead=24):
    day = init.strftime("%Y%m%d")
    if model == "GFS":
        locator = f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{day}/00/atmos/gfs.t00z.pgrb2.0p25.f{lead:03d}"
    else:
        locator = f"https://storage.googleapis.com/ecmwf-open-data/{day}/00z/ifs/0p25/oper/{day}000000-{lead}h-oper-fc.grib2"
    return {
        "source": model,
        "file": f"{model.lower()}{day}-{lead}.grb",
        "sha256": sha256(b"abc").hexdigest(),
        "bytes": "3",
        "locator": locator,
        "detail": "bytes=2-4",
    }


def receipt(row):
    return {
        "source": row["source"],
        "file": row["file"],
        "provider_url": row["locator"],
        "range": row["detail"],
        "expected_bytes": 3,
        "actual_bytes": 3,
        "expected_sha256": row["sha256"],
        "actual_sha256": row["sha256"],
        "status": "verified",
        "http_status": 206,
        "headers": {"content-range": "bytes 2-4/10", "content-length": "3", "last-modified": "Mon, 31 Aug 2026 12:00:00 GMT"},
    }


def test_transfer_accepts_exact_bound_range_and_utc_time():
    row = example()
    assert validate_transfer(row, receipt(row), b"abc") == datetime(2026, 8, 31, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    "field",
    [
        "source",
        "file",
        "provider_url",
        "range",
        "expected_bytes",
        "actual_bytes",
        "expected_sha256",
        "actual_sha256",
        "status",
        "http_status",
    ],
)
def test_transfer_rejects_receipt_binding_mismatch(field):
    row = example()
    evidence = receipt(row)
    evidence[field] = "changed"
    with pytest.raises(ValueError):
        validate_transfer(row, evidence, b"abc")


@pytest.mark.parametrize("field,value", [("content-range", "bytes 2-5/10"), ("content-length", "4"), ("last-modified", "invalid")])
def test_transfer_rejects_bad_provider_headers(field, value):
    row = example()
    evidence = receipt(row)
    evidence["headers"][field] = value
    with pytest.raises(ValueError):
        validate_transfer(row, evidence, b"abc")


def test_transfer_rejects_different_or_truncated_body():
    row = example()
    for body in (b"ab", b"abd"):
        with pytest.raises(ValueError):
            validate_transfer(row, receipt(row), body)


def full_frame():
    return [example(model, date(2026, 8, 31) + timedelta(days=i), lead) for i in range(30) for model in ("GFS", "IFS") for lead in (24, 48)]


def test_september_frame_contains_all_models_days_and_leads():
    rows = full_frame()
    result = september_inputs(reversed(rows))
    assert len(result) == 120
    assert result["GFS", date(2026, 8, 31), 24]["file"] == "gfs20260831-24.grb"
    assert result["IFS", date(2026, 9, 29), 48]["file"] == "ifs20260929-48.grb"


def test_september_frame_rejects_missing_duplicate_and_wrong_identity():
    rows = full_frame()
    with pytest.raises(ValueError):
        september_inputs(rows[:-1])
    with pytest.raises(ValueError):
        september_inputs(rows[:-1] + rows[:1])
    for bad in ({"file": "ifs20260930-48.grb"}, {"source": "GFS"}, {"file": "ifs20260929-72.grb"}):
        with pytest.raises(ValueError):
            september_inputs(rows[:-1] + [rows[-1] | bad])


def test_http_date_does_not_depend_on_localized_weekday_names(monkeypatch):
    from research.source412.v42 import forecast

    class Localized(datetime):
        def strftime(self, fmt):
            raise AssertionError("HTTP date validation must be locale independent")

    monkeypatch.setattr(forecast, "parsedate_to_datetime", lambda _: Localized(2026, 8, 31, 12, tzinfo=UTC))
    row = example()
    assert validate_transfer(row, receipt(row), b"abc") == datetime(2026, 8, 31, 12, tzinfo=UTC)


@pytest.mark.parametrize("model,master,unit,step", [("GFS", 2, 255, 0), ("IFS", 32, 13, 450)])
def test_rejects_changed_accumulation_definition(model, master, unit, step):
    from research.source412.v42.forecast import _check_accumulation

    meta = dict(
        tablesVersion=master,
        localTablesVersion=1,
        typeOfTimeIncrement=2,
        indicatorOfUnitForTimeIncrement=unit,
        timeIncrement=step,
        numberOfTimeRange=1,
        numberOfMissingInStatisticalProcess=0,
        typeOfStatisticalProcessing=1,
    )
    _check_accumulation(model, meta.get)
    for key in meta:
        with pytest.raises(ValueError, match="accumulation"):
            _check_accumulation(model, (meta | {key: meta[key] + 1}).get)
