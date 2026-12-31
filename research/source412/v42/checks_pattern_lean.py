"""Differential and rejection controls for the supplied rainfall frames."""

import subprocess
from pathlib import Path

CHECKER = Path(__file__).with_name("RainPattern.lean").resolve()


def test_pattern_batch():
    # i, site, rain, paired-and-clean, paired amount, own 1 / 24 / max,
    # origin family, two groups of (donor index, slot, station, period, value),
    # two eligibility bits followed by two match bits.
    base = [7, 123, 20, 1, 10, 5, 10, 10, 1, 3, 1, 124, 3, 20, 1, 2, 125, 6, 20, 1, 1, 1, 1]
    cases = []

    def add(values, verdict):
        cases.append((" ".join(map(str, values)), str(verdict).lower()))

    add(base, True)
    for pos, value in enumerate(base):
        changed = base.copy()
        changed[pos] = {
            0: 8,
            1: 124,
            2: 21,
            3: 0,
            4: -1,
            5: -1,
            6: 9,
            7: 20,
            8: 0,
            9: 4,
            10: 2,
            11: 123,
            12: 25,
            13: 21,
            14: 2,
            15: 5,
            16: 123,
            17: 2,
            18: -1,
        }.get(pos, 1 - value)
        add(changed, False)
    for period in (0, 1, 2, 3, 4, 6, 12, 23, 24, 25):
        frame = base.copy()
        frame[12] = frame[17] = period
        frame[21] = int(1 <= period <= 24)
        frame[22] = int(period in {1, 3, 6, 12, 24})
        add(frame, True)
    for i in (0, 1, 2, 4, 5, 9, 10, 999):
        frame = base.copy()
        frame[0] = i
        frame[9:11] = divmod(i, 2)
        frame[14:16] = divmod(i, 5)
        if i == 0:
            # The first report supplies its own first slot in both layouts.
            frame[11:14] = frame[16:19] = [frame[1], 1, frame[5]]
            frame[21:23] = [0, 0]
        elif i == 1:
            # Both layouts select the same second slot of the first report.
            frame[16:19] = frame[11:14]
        add(frame, True)
        if i in (0, 1):
            # Even when the predicted hit bits agree with the altered values,
            # an identical physical slot cannot contain two different readings.
            for pos, val in [(16, 456), (17, 12), (18, 21)]:
                changed = frame.copy()
                changed[pos] = val
                changed[22] = int(changed[16] != changed[1] and changed[18] == changed[2])
                add(changed, False)
        if i == 0:
            foreign = frame.copy()
            foreign[11:14] = foreign[16:19] = [456, 3, 20]
            foreign[21:23] = [1, 1]
            add(foreign, False)
            too_large = frame.copy()
            too_large[13] = too_large[18] = frame[7] + 1
            add(too_large, False)
            for duration, reading in [(1, frame[5]), (24, frame[6])]:
                local = frame.copy()
                local[12:14] = local[17:19] = [duration, reading]
                add(local, True)
                local[13] = local[18] = reading - 1
                add(local, False)
    for malformed in ([], base[:-1], base + [0], ["07", *base[1:]], ["-2", *base[1:]], ["9" * 513]):
        add(malformed, False)
    inputs = "".join(f"{line}\n" for line, _ in cases) + " ".join(map(str, base))
    result = subprocess.run(["lean", "--run", str(CHECKER)], input=inputs, text=True, capture_output=True, timeout=60, check=True)
    assert result.stdout.splitlines() == [expected for _, expected in cases] + ["false"]
