import subprocess
from pathlib import Path

import pytest

BIN = Path("lean/.lake/build/bin")
REPORTS = "1 0 1 0 0 1000 2 300 500 2000"
QUERY = "1 1 1 1 1 1 2 1 1 300 500 2000 1 0 0 1000"


def check(lines):
    return subprocess.run([BIN / "station_audit"], input="\n".join(lines) + "\n", text=True, capture_output=True)


def test_separated_and_boundaries():
    assert check([REPORTS, QUERY]).stdout == "1 1\n"
    for extra in (" 3 400 400 1900", " 2 300 500 2000", " 1 0 0 1000"):
        assert check([REPORTS + extra, QUERY]).returncode
    assert check([REPORTS + " 3 401 400 1900", QUERY]).returncode == 0
    assert check([REPORTS + " 3 300 500 2000", QUERY.replace("1 1 1 1 1 1 2", "1 1 2 2 2 2 2")]).returncode == 0


@pytest.mark.parametrize(
    "lines",
    [
        [],
        [QUERY],
        [REPORTS, REPORTS, QUERY],
        [REPORTS, QUERY.replace("2000", "2001")],
        [REPORTS, QUERY.replace("1 1 1 1", "2 1 1 1", 1)],
        [REPORTS, QUERY.replace("1 1 1 1", "1 1 -1 1", 1)],
    ],
)
def test_bad_stream(lines):
    assert check(lines).returncode


def test_order():
    row = [""] * 329
    row[0] = "LGM00026544"
    row[2] = "2026-07-01T00:00:00"
    for i, x in [(11, "15.0"), (41, "1.9"), (23, "996.6")]:
        row[i : i + 6] = [x, "", "", "FM94_1", "412", "WMO-26544"]
    group = ["27315,0,100000"] * 26
    group[2] = "28815,19,99660"
    text = f"26544 {row[2]} 4 {','.join(group)}\n{'|'.join(row)}\n"
    for old, new in [
        (" 4 ", " 5 "),
        (" 4 ", " 26 "),
        ("412", "413"),
        ("996.6", "996.5"),
        ("28815", "28825"),
        ("WMO-26544", "WMO-26346"),
        ("15.0", "15.0001"),
    ]:
        assert subprocess.run([BIN / "station_order"], input=text.replace(old, new), text=True).returncode
    assert subprocess.check_output([BIN / "station_order"], input=text, text=True) == "1\n"


def test_april_cross_check():
    from research.station.fixture import check_fields

    raw = [76, 61, 2026, 4, 1, 16, 0, 100690.0, 296.35, -10, 2.4000000000000004]
    assert check_fields(110, raw) == "76,61,2026,4,1,16,0,29635,24,100690,101170\n"
    for i in range(len(raw)):
        changed = raw.copy()
        changed[i] += 0.01
        with pytest.raises(ValueError):
            check_fields(110, changed)
