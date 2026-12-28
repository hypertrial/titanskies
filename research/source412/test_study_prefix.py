"""Synthetic logical-record and prefix-boundary checks."""

import csv
import io
import tarfile

import pytest
from research.source412 import study_prefix as prefix

SLOTS = [15, 27, 45, *range(60, 110)]


def fixture(*, duplicate=False, wrong_station=False, bad_width=False, bad_schema=False, bare=False):
    header = [f"column_{i}" for i in range(329)]
    header[0], header[2] = "STATION", "DATE"
    for i in SLOTS:
        header[i] = f"field_{i}_Source_Code"
    for i, label in ((15, "temperature"), (27, "station_level_pressure"), (45, "wind_speed")):
        header[i] = label + "_Source_Code"
    if bad_schema:
        header[60] = header[61]
    row = ["" for _ in header]
    row[0] = "WRONG" if wrong_station else "ABCDEFGHIJK"
    row[2] = "2026-04-04T00:00:00"
    row[15], row[14] = "412", "FM12"
    row[27], row[26] = "412", "FM94_1"
    row[200] = 'quoted "remark"\nsecond line'
    if bad_width:
        row.pop()
    text = io.StringIO(newline="")
    writer = csv.writer(text, delimiter="|", lineterminator="\n")
    writer.writerow(header)
    writer.writerow(row)
    data = text.getvalue().encode()
    target = io.BytesIO()
    with tarfile.open(fileobj=target, mode="w") as archive:
        for ordinal in range(2 if duplicate else 1):
            name = "GHCNh_ABCDEFGHIJK_2026.psv"
            info = tarfile.TarInfo(name if bare or ordinal else "./" + name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return target.getvalue(), len(data)


def scan(raw, size):
    return prefix._scan(io.BytesIO(raw), size, "20260502", lambda: None)


@pytest.mark.parametrize("bare", [True, False])
def test_quoted_multiline_record_and_separate_report_labels(bare):
    raw, _ = fixture(bare=bare)
    result = scan(raw, len(raw))
    assert result["members"] == 1
    assert result["records"] == result["source_412_rows"] == 1
    assert result["source_412_field_occurrences"] == 2
    assert result["report_labels"] == {"FM12": 1, "FM94_1": 1}


def test_complete_member_requires_512_extra_bytes():
    raw, length = fixture()
    boundary = 512 + length + 512
    assert scan(raw, boundary - 1)["members"] == 0
    assert scan(raw, boundary)["members"] == 1


@pytest.mark.parametrize("fault", ["duplicate", "wrong_station", "bad_width", "bad_schema"])
def test_invalid_members_and_logical_rows_refused(fault):
    raw, _ = fixture(**{fault: True})
    with pytest.raises(ValueError):
        scan(raw, len(raw))


def test_scan_checks_deadline_during_member_iteration():
    raw, _ = fixture()

    def expired():
        raise TimeoutError("synthetic deadline")

    with pytest.raises(TimeoutError):
        prefix._scan(io.BytesIO(raw), len(raw), "20260502", expired)


def test_unapproved_edition_fails_before_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(prefix, "__file__", str(tmp_path / "a/b/c/study_prefix.py"))
    with pytest.raises(ValueError, match="edition"):
        prefix.run(tmp_path / "titanskies-data", "20260503", deadline=0)
