"""Independent batch controls for the station-day arithmetic checker."""

import subprocess
from pathlib import Path

CHECKER = Path(__file__).with_name("StationDay.lean").resolve()


def frame(axis=0, mean=1000, code="24", offset=0, delta=24000):
    published = [1000] * 24
    published[0] += offset
    changes = [delta, -1] + [0] * 22
    hits = [1, 1] + [0] * 22
    named = [p + d for p, d in zip(published, changes, strict=True)]
    total = sum(published)
    change = sum(changes)
    reproduces = int(mean != "NA" and code == "24" and abs(total - 24 * mean) < 1200)
    head = [
        axis,
        mean,
        code,
        total,
        change,
        sum(min(x, 0) for x in changes),
        sum(max(x, 0) for x in changes),
        sum(hits),
        reproduces,
        int(abs(change) >= 24000),
    ]
    rows = [[i, published[i], named[i], hits[i], changes[i]] for i in range(24)]
    return [str(x) for x in head + [x for row in rows for x in row]]


def test_station_day_arithmetic_batch():
    cases = []

    def add(tokens, expected):
        cases.append((" ".join(tokens), "true" if expected else "false"))

    for axis in range(3):
        for offset in [-1200, -1199, 0, 1199, 1200]:
            add(frame(axis=axis, offset=offset), True)
        for value in [23999, 24001, -23999, -24001]:
            add(frame(axis=axis, delta=value), True)
        add(frame(axis=axis, mean="NA"), True)
        add(frame(axis=axis, code="23"), True)

    base = frame()
    for position in [3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15]:
        altered = base.copy()
        altered[position] = str(int(altered[position]) + 1)
        add(altered, False)
    for position, token in [
        (0, "3"),
        (3, "+24000"),
        (4, "023999"),
        (5, "-0"),
        (7, "02"),
        (10, "00"),
        (11, "+1000"),
        (13, "01"),
        (14, "024000"),
    ]:
        altered = base.copy()
        altered[position] = token
        add(altered, False)
    add(base[:-1], False)
    add(base + ["0"], False)
    no_hits = frame()
    for i in range(24):
        no_hits[10 + i * 5 + 2] = no_hits[10 + i * 5 + 1]
        no_hits[10 + i * 5 + 3] = "0"
        no_hits[10 + i * 5 + 4] = "0"
    no_hits[4:10] = ["0", "0", "0", "0", "1", "0"]
    add(no_hits, False)
    add(frame(mean="NA")[:8] + ["1"] + frame(mean="NA")[9:], False)
    add(frame(code="23")[:8] + ["1"] + frame(code="23")[9:], False)

    result = subprocess.run(
        ["lean", "--run", str(CHECKER)],
        input="\n".join(line for line, _ in cases) + "\n",
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    actual = result.stdout.splitlines()
    assert len(actual) == len(cases), result.stdout
    for index, (observed, (line, expected)) in enumerate(zip(actual, cases, strict=True)):
        assert observed == expected, (index, line, expected, observed)
