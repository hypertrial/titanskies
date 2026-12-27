"""Synthetic differential tests for the independent station reader."""

import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.fixture(scope="module")
def readers(tmp_path_factory):
    root = tmp_path_factory.mktemp("station-readers")
    c, cpp = root / "second", root / "first"
    subprocess.run(
        ["cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-O2", str(HERE / "bettong_station_second.c"), "-o", str(c)], check=True, timeout=30
    )
    subprocess.run(["c++", "-std=c++17", "-O2", str(HERE / "bettong_census.cpp"), "-o", str(cpp)], check=True, timeout=30)
    return c, cpp


def fixture():
    header = ["STATION", "DATE", "Station_name"]
    for name in ("temperature", "wind_speed", "station_level_pressure"):
        header.extend(
            [
                name,
                *(name + suffix for suffix in ("_Measurement_Code", "_Quality_Code", "_Report_Type", "_Source_Code", "_Source_Station_ID")),
            ]
        )
    header.append("REM")
    header.extend(f"unused_{i}" for i in range(329 - len(header)))
    row = [""] * 329
    row[:3] = ["Abc-Def_123", "2026-01-01", '"station|name"']
    row[header.index("temperature")] = "1.20"
    row[header.index("temperature_Source_Code")] = "412"
    row[header.index("temperature_Source_Station_ID")] = "native"
    row[header.index("REM")] = '"first|line\r\n\r\nnext ""escaped"""'
    return header, row


def execute(path, payload):
    return subprocess.run([str(path), "--members"], input=payload, capture_output=True, timeout=15)


def test_repeated_occurrences_multiline_and_physical_member_counts(readers):
    header, row = fixture()
    first = ("|".join(header) + "\r\n" + ("|".join(row) + "\r\n") * 2).encode()
    row[0] = "xyZ_123-abc"
    second = ("|".join(header) + "\n" + "|".join(row) + "\n").encode()
    c, cpp = (execute(path, first + second) for path in readers)
    assert c.returncode == cpp.returncode == 0, (c.stderr, cpp.stderr)
    assert c.stdout == cpp.stdout
    members = [x for x in c.stderr.splitlines() if x.startswith(b"member\t")]
    assert members == [f"member\t1\t{len(first)}\tAbc-Def_123".encode(), f"member\t2\t{len(second)}\txyZ_123-abc".encode()]
    assert members == [x for x in cpp.stderr.splitlines() if x.startswith(b"member\t")]
    assert [line.split(b"|")[1] for line in c.stdout.splitlines()[1:]] == [b"2", b"3", b"2"]


@pytest.mark.parametrize("fault", ["missing_eof", "short", "extra", "unclosed", "nonrem_quote", "nul", "mixed"])
def test_malformed_records_are_rejected_by_both(readers, fault):
    header, row = fixture()
    if fault == "short":
        row.pop()
    elif fault == "extra":
        row.append("extra")
    elif fault == "unclosed":
        row[header.index("REM")] = '"unterminated'
    elif fault == "nonrem_quote":
        row[header.index("temperature")] = '"1.20"'
    elif fault == "nul":
        row[header.index("REM")] = '"a\n\x00b"'
    text = "|".join(header) + "\n" + "|".join(row)
    if fault == "mixed":
        changed = row.copy()
        changed[0] = "xyZ_123-abc"
        text += "\n" + "|".join(changed)
    if fault != "missing_eof":
        text += "\n"
    for binary in readers:
        assert execute(binary, text.encode()).returncode != 0


def test_record_limit_inclusive_matches_first_reader(readers):
    header, row = fixture()
    row[header.index("REM")] = '""'
    raw = "|".join(row)
    padding = 16 * 1024 * 1024 - len(raw.encode())
    row[header.index("REM")] = '"' + "x" * padding + '"'
    record = "|".join(row).encode()
    assert len(record) == 16 * 1024 * 1024
    payload = ("|".join(header) + "\n").encode() + record + b"\n"
    c, cpp = (execute(path, payload) for path in readers)
    assert cpp.returncode == 0, cpp.stderr
    assert c.returncode == 0, c.stderr
    assert c.stdout == cpp.stdout


def test_record_above_limit_is_refused_by_both(readers):
    header, row = fixture()
    row[header.index("REM")] = '""'
    padding = 16 * 1024 * 1024 + 1 - len("|".join(row).encode())
    row[header.index("REM")] = '"' + "x" * padding + '"'
    record = "|".join(row).encode()
    assert len(record) == 16 * 1024 * 1024 + 1
    payload = ("|".join(header) + "\n").encode() + record + b"\n"
    for binary in readers:
        assert execute(binary, payload).returncode != 0


@pytest.mark.parametrize("name", ['"first\nsecond"', '"station"\r'])
def test_invalid_station_names_refused(readers, name):
    header, row = fixture()
    row[header.index("Station_name")] = name
    payload = ("|".join(header) + "\n" + "|".join(row) + "\n").encode()
    for binary in readers:
        assert execute(binary, payload).returncode != 0
