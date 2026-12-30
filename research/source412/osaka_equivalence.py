"""Verify the scoped Osaka station rows against the pinned historical archive.

This check covers September rows and their reported quantities only. It does not
establish full-file identity, acquisition history or independent review.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import stat
import tarfile
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


@dataclass(frozen=True)
class Pins:
    archive_size: int = 81284500
    archive_sha256: str = "c36828095025ac2bd0fe6bc7a997b001f726d1fe9f943b3ceecccaaeab9ac0d4"
    september_sha256: str = "2431df862182ddb0dc37bf1029e44784b2f93a6816b4971eca4b953f4b810e53"
    reported_sha256: str = "a903ec01d6ded9aa7d4ef39074474e001c7f77bf4b538692ad60862ad5d0bce9"


PINS = Pins()
MEMBER = "./SSOD_JAM00047772_2026.csv"
MAX_MEMBER = 16 * 1024 * 1024
MAX_REPORTED = 1024 * 1024
MAX_TOTAL_DECODED = 8 * 1024 * 1024 * 1024
MAX_MEMBERS = 1000000
PREFIX = b"JAM00047772,OSAKA,2026-09-"
REQUIRED = {"STATION", "Station_name", "DATE", "total_precipitation_Measurement_Code", "total_precipitation"}


def _open_regular(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = os.fdopen(fd, "rb")
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        stream.close()
        raise ValueError("input must be a regular, unlinked file")
    return stream, info


def _unchanged(stream, before):
    after = os.fstat(stream.fileno())
    if not os.path.samestat(before, after) or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ctime_ns,
    ):
        raise ValueError("input changed while reading")


def _read_bounded(path: Path, maximum: int):
    stream, before = _open_regular(path)
    with stream:
        if before.st_size > maximum:
            raise ValueError("input exceeds byte limit")
        data = stream.read(maximum + 1)
        if len(data) != before.st_size or len(data) > maximum:
            raise ValueError("input changed or exceeds byte limit")
        _unchanged(stream, before)
        return data


def _member_bytes(path: Path, pins: Pins):
    stream, before = _open_regular(path)
    with stream:
        if before.st_size != pins.archive_size:
            raise ValueError("archive size mismatch")
        digest = hashlib.sha256()
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
        if digest.hexdigest() != pins.archive_sha256:
            raise ValueError("archive digest mismatch")
        _unchanged(stream, before)
        stream.seek(0)
        found = None
        total = count = 0
        with tarfile.open(fileobj=stream, mode="r|gz") as archive:
            for item in archive:
                count += 1
                total += item.size
                if count > MAX_MEMBERS or total > MAX_TOTAL_DECODED:
                    raise ValueError("archive exceeds decoded limits")
                if item.name != MEMBER:
                    continue
                if found is not None or not item.isfile() or item.issparse() or item.size > MAX_MEMBER:
                    raise ValueError("invalid or duplicate station member")
                member = archive.extractfile(item)
                if member is None:
                    raise ValueError("station member is missing")
                found = member.read(MAX_MEMBER + 1)
                if len(found) != item.size:
                    raise ValueError("station member truncated")
        _unchanged(stream, before)
        if found is None:
            raise ValueError("station member missing")
        return found


def _september(data: bytes):
    # The published digest removes carriage returns and appends LF to every row.
    lines = data.replace(b"\r", b"").split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    if not lines:
        raise ValueError("station CSV is empty")
    try:
        header = next(csv.reader([lines[0].decode("utf-8-sig")], strict=True))
    except (UnicodeError, csv.Error, StopIteration) as error:
        raise ValueError("invalid station header") from error
    if len(set(header)) != len(header) or not REQUIRED <= set(header):
        raise ValueError("station header missing or duplicated fields")
    try:
        parsed = list(csv.reader((line.decode("utf-8") for line in lines[1:]), strict=True))
    except (UnicodeError, csv.Error) as error:
        raise ValueError("invalid station CSV") from error
    if any(len(row) != len(header) for row in parsed):
        raise ValueError("station row width mismatch")
    all_rows = [dict(zip(header, row, strict=True)) for row in parsed]
    if any(row["STATION"] != "JAM00047772" or row["Station_name"] != "OSAKA" for row in all_rows):
        raise ValueError("station identity mismatch")
    selected_pairs = [(line, row) for line, row in zip(lines[1:], all_rows, strict=True) if row["DATE"].startswith("2026-09-")]
    if len(selected_pairs) != 30 or any(not line.startswith(PREFIX) for line, _ in selected_pairs):
        raise ValueError("expected exactly 30 September rows")
    selected = [line for line, _ in selected_pairs]
    rows = [row for _, row in selected_pairs]
    dates = [f"2026-09-{day:02}" for day in range(1, 31)]
    if [row["DATE"] for row in rows] != dates:
        raise ValueError("station dates missing, duplicated or reordered")
    return header, selected, rows


def _reported(data: bytes):
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
        if reader.fieldnames != ["day", "count", "ssod"]:
            raise ValueError("invalid reported header")
        rows = list(reader)
    except (UnicodeError, csv.Error) as error:
        raise ValueError("invalid reported CSV") from error
    if len(rows) != 30 or [row.get("day") for row in rows] != [f"2026-09-{day:02}" for day in range(1, 31)]:
        raise ValueError("reported dates missing, duplicated or reordered")
    if any(
        None in row
        or not isinstance(row["count"], str)
        or not isinstance(row["ssod"], str)
        or not re.fullmatch(r"[0-9]{1,64}", row["count"])
        or not re.fullmatch(r"[0-9]{1,64}", row["ssod"])
        for row in rows
    ):
        raise ValueError("invalid reported quantity")
    return rows


def verify(archive: Path, annual: Path, reported: Path, *, pins: Pins = PINS):
    original_header, original_lines, original_rows = _september(_member_bytes(archive, pins))
    normalized = b"\n".join(original_lines) + b"\n"
    if hashlib.sha256(normalized).hexdigest() != pins.september_sha256:
        raise ValueError("historical September digest mismatch")
    annual_bytes = _read_bounded(annual, MAX_MEMBER)
    current_header, current_lines, _ = _september(annual_bytes)
    if current_header != original_header or current_lines != original_lines:
        raise ValueError("annual September rows differ from archive")
    reported_bytes = _read_bounded(reported, MAX_REPORTED)
    if hashlib.sha256(reported_bytes).hexdigest() != pins.reported_sha256:
        raise ValueError("reported data digest mismatch")
    reported_rows = _reported(reported_bytes)
    for row, expected in zip(original_rows, reported_rows, strict=True):
        if row["total_precipitation_Measurement_Code"] != expected["count"]:
            raise ValueError("reported measurement code differs")
        amount = row["total_precipitation"]
        if len(amount) > 64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", amount):
            raise ValueError("invalid precipitation")
        if Fraction(amount) * 1000 != int(expected["ssod"]):
            raise ValueError("reported precipitation differs")
    return {
        "scope": "osaka_september_2026_rows",
        "rows": 30,
        "archive_sha256": pins.archive_sha256,
        "annual_sha256": hashlib.sha256(annual_bytes).hexdigest(),
        "reported_sha256": pins.reported_sha256,
        "normalized_rows_sha256": pins.september_sha256,
        "whole_file_identity": False,
        "independent_review": "not_established",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("annual", type=Path)
    parser.add_argument("reported", type=Path)
    args = parser.parse_args()
    result = verify(args.archive, args.annual, args.reported)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
