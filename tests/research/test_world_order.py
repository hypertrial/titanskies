import subprocess
from pathlib import Path

CHECK = Path("lean/.lake/build/bin/world_order")


def run(lines):
    return subprocess.run([CHECK], input="\n".join(lines) + "\n", text=True, capture_output=True)


def test_all_positions_and_negative_predictions():
    for length in range(1, 12):
        data = " ".join(f"{i} {i + 1} {27315 + i} {i} {i}" for i in range(length))
        lines = [f"0 20260601 0 {length} {data}"]
        expected = 0
        for i in range(length):
            for donor in range(length):
                if donor == i:
                    continue
                hit = int(i > 0 and i % 2 == 0 and i // 2 == donor)
                expected += hit
                lines.append(f"1 20260601 0 {length} {i} {i} {i + 1} {10 * donor} {100 * donor} {100 * donor} {hit} 18 2 {len(lines)} MX")
        if length > 1:
            assert run(lines).stdout == f"18,MX,{len(lines) - 1},{expected}\n"
            assert run([lines[0], lines[1].replace(" 0 18 ", " 1 18 ")]).returncode


def test_reject_tampering_and_keep_missing_slot():
    header = "0 20260401 3 3 3 1 -1 -1 -1 4 2 27415 1 1 6 3 27515 2 2"
    row = "1 20260401 3 3 2 6 3 1000 100 100 1 18 1 3 EN"
    assert run([header, row]).stdout == "18,EN,1,1\n"
    for old, new in [("4 2 27415", "3 2 27415"), ("27415", "-1"), ("4 2 27415", "4 3 27415"), ("3 1 -1 -1 -1 ", "")]:
        assert run([header.replace(old, new), row]).returncode
    for line in [row.replace(" 6 3 ", " 4 3 "), row.replace("1000", "2000"), row.replace("20260401", "20260402")]:
        assert run([header, line]).returncode
    assert run([header, header, row]).returncode
    assert run([header]).returncode
    assert run([header, row, row]).returncode
    assert run([header, row, row.replace("18 1 3", "18 01 3")]).returncode
    assert run([header, row, row.replace("18 1 3", "21 1 3")]).returncode == 0
