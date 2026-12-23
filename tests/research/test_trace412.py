"""Synthetic, independent bit packing and mutation tests for the pinned Belgian replay."""

import itertools
import subprocess
from pathlib import Path

import pytest
from research.station.trace_compare import observed, value

IDS = [6414, 6418, 6434, 6438, 6439, 6447, 6455, 6459, 6464, 6472, 6477, 6484, 6494]
BINARY = Path("lean/.lake/build/bin/trace_412")


def write_field(buf, offset, width, n):
    assert 0 <= n < 2**width
    for bit in range(width):
        k = offset + bit
        mask = 128 >> (k % 8)
        if n & (1 << (width - 1 - bit)):
            buf[k // 8] |= mask
        else:
            buf[k // 8] &= 255 - mask


def fixture():
    head = [""] * 329
    head[0] = "STATION"
    head[2] = "DATE"
    for off, name in [
        (11, "temperature"),
        (17, "dew_point_temperature"),
        (23, "station_level_pressure"),
        (29, "sea_level_pressure"),
        (35, "wind_direction"),
        (41, "wind_speed"),
        (53, "precipitation"),
        (59, "relative_humidity"),
    ]:
        head[off] = name
        for j, s in enumerate(["Measurement_Code", "Quality_Code", "Report_Type", "Source_Code", "Source_Station_ID"], 1):
            head[off + j] = name + "_" + s
    rows = ["|".join(head)]
    packets = []
    base = bytearray(399)
    base[:24] = bytes.fromhex("4255465200018f040000160000e300000000000001270007")
    base[30:45] = bytes.fromhex("00000b00000100c196c76000016200")
    base[-4:] = b"7777"
    for off in [1139, 1304, 1376, 1431, 1477, 1720, 1772, 1841, 1895, 1941, 2045, 2489, 2660, 2717, 2764, 3007, 3038]:
        write_field(base, off, 1, 1)
    for off, w, n in [
        (1524, 8, 3),
        (1619, 8, 3),
        (2098, 12, 2038),
        (703, 12, 2026),
        (715, 4, 12),
        (524, 7, 6),
        (3057, 14, 16383),
        (3080, 12, 4095),
        (3092, 16, 65535),
        (3071, 9, 511),
        (1002, 14, 10100),
        (2110, 9, 108),
    ]:
        write_field(base, off, w, n)
    for j, duration in enumerate([1, 3, 6, 12, 24]):
        write_field(base, 2514 + 26 * j, 12, 2048 - duration)
        write_field(base, 2526 + 26 * j, 14, 1)
    same = 71
    for h in range(154):
        temps = []
        for i, sid in enumerate(IDS):
            p = base.copy()
            day, hour = 17 + h // 24, h % 24
            t = 625 + i * 100
            if same and i > 0 and i % 2 == 0:
                t = temps[i // 2]
                same -= 1
            temps.append(t)
            donor = i // 2
            high = i == 0 and h < 20
            dew = temps[donor] + (167 if high else 0)
            for off, w, n in [
                (531, 10, sid % 1000),
                (719, 6, day),
                (725, 5, hour),
                (1100, 16, 27315 + t),
                (1116, 16, 27315 + dew),
                (988, 14, 9900 + i * 10),
                (2119, 12, 10 + i * 10),
            ]:
                write_field(p, off, w, n)
            packets.append(p)
            if h >= 68 or sid == 6459:
                continue
            r = [""] * 329
            r[0] = f"BEM0000{sid}"
            r[2:8] = [f"2026-12-{day}T{hour:02d}:00:00", "2026", "12", str(day), f"{hour:02d}", "00"]
            fields = {}
            if h < 64:
                fields = {17: f"{dew / 100:.2f}", 29: "1010.0"}
                if len(rows) <= 228:
                    fields[53] = "0.0"
                if i % 2 == 0:
                    fields.update(
                        {
                            11: f"{temps[donor] / 100:.2f}",
                            23: f"{990 + donor}.0",
                            35: "108",
                            41: f"{1 + donor}.0",
                            59: "112" if high else "100",
                        }
                    )
            for k, v in fields.items():
                r[k : k + 6] = [v, "D" if k == 59 else "", "3" if k == 59 and high else "", "FM94_1", "412", f"WMO-0{sid}"]
            rows.append("|".join(r))
    return packets, rows


def test_byte_replay(tmp_path):
    packets, rows = fixture()
    binary, lines = tmp_path / "capture", tmp_path / "lines"

    def run(payload, text, ok=False):
        binary.write_bytes(payload)
        lines.write_text("\n".join(text) + "\n")
        p = subprocess.run([BINARY, binary, lines], capture_output=True, timeout=30)
        if ok:
            assert p.returncode == 0, p.stderr
            assert len(p.stdout.splitlines()) == 2002
        else:
            assert p.returncode != 0
        return p.stdout

    raw = b"".join(packets)
    output = run(raw, rows, True)
    assert run(b"".join(reversed(packets)), [rows[0], *reversed(rows[1:])], True) == output
    run(raw[:-1], rows)
    run(raw[:399] * 2 + raw[798:], rows)
    extra = rows.copy()
    fields = rows[2].split("|")
    fields[59:65] = ["99", "D", "", "FM94_1", "412", "WMO-06418"]
    extra[2] = "|".join(fields)
    run(raw, extra)
    run(raw, rows + [rows[1]])
    run(raw, rows[:-1])
    for offset in [0, 531, 730, 2098, 2514, 1100, 2119, 988, 1116, 1002, 2110, 2526, 3160]:
        damaged = bytearray(raw)
        damaged[offset // 8] ^= 128 >> (offset % 8)
        run(damaged, rows)
    for line, idx, new in [
        (0, 15, "station"),
        (1, 2, "2026-12-17T00:01:00"),
        (1, 11, "6.2501"),
        (1, 12, "D"),
        (1, 13, "3"),
        (1, 16, "WMO-06418"),
        (1, 59, "111"),
        (1, 61, ""),
        (3, 61, "3"),
        (2, 29, "1009.9"),
    ]:
        altered = rows.copy()
        cells = altered[line].split("|")
        cells[idx] = new
        altered[line] = "|".join(cells)
        run(raw, altered)


def test_decimal_keys_and_nulls():
    assert value({"t": "27315"}, 0, 0) == 0
    assert value({"t2": ""}, 0, 1) is None
    r = {
        "STATION": "BEM00006414",
        "temperature_Source_Code": "412",
        "temperature_Report_Type": "FM94_1",
        "temperature_Source_Station_ID": "WMO-06414",
        "temperature": "-1.23",
    }
    assert observed(r, 0) == -1230
    assert observed(dict(r, temperature_Report_Type="FM12"), 0) is None
    for bad in [dict(r, temperature="0.0123"), dict(r, temperature_Source_Station_ID="WMO-06418")]:
        with pytest.raises(ValueError):
            observed(bad, 0)


def test_all_short_interleavings():
    for n in range(1, 5):
        for cells in itertools.product((None, 0, 1), repeat=2 * n):
            records = [
                {"w": str(a) if a is not None else "", "w2": str(b) if b is not None else ""}
                for a, b in zip(cells[::2], cells[1::2], strict=True)
            ]
            for i, v in enumerate(cells):
                assert value(records[i // 2], 1, i % 2) == (None if v is None else v * 100)


def test_permutation_certificates():
    row = "18 202604011000 TEST ABC123 3 3 1 2 2,1,3 1,2,3 1 2 3 4 5 6 7 8 9 10 11 12 1 2 3 4 5 6 changed_donor"

    def run(data):
        return subprocess.run([BINARY, "--order"], input=data + "\n", text=True, capture_output=True)

    assert run(row).stdout == "18,changed_donor,1\n"
    assert run(row.replace("1 2 3 4 5 6 changed_donor", "7 8 9 4 5 6 same_donor")).stdout == "18,same_donor,1\n"
    for altered in [
        row + "\n" + row,
        row.replace("2,1,3", "2,1,4"),
        row.replace("2,1,3", "2,2,3"),
        row.replace(" 3 3 1 2 ", " 2 3 1 2 "),
        row.replace("1 2 3 4 5 6 changed_donor", "1 2 4 4 5 6 changed_donor"),
        row.replace("changed_donor", "same_donor"),
        "",
    ]:
        assert run(altered).returncode


def test_humidity_inequalities_and_coverage():
    def run(data):
        return subprocess.run([BINARY, "--humidity"], input=data + "\n", text=True, capture_output=True)

    row = "18 10 2 1 2 6250 8450 7920 7920 112000 D 3"
    assert run(row).stdout == "1,1\n"
    assert run(row.replace("8450", "7000")).stdout == "1,0\n"
    for altered in [
        row + "\n" + row,
        row.replace("112000", "111000"),
        row.replace("7920 7920", "7920 7921"),
        row.replace("D 3", "D 0"),
        row.replace("1 2 6250", "1 1 6250"),
        row.replace("6250", "7920"),
        "",
    ]:
        assert run(altered).returncode


def test_notice_utc_and_completely_missing_hour(tmp_path):
    from research.station.trace_pilot import forecasts
    from research.station.trace_wis import utc_minute

    assert utc_minute("2026-12-18T00:00:00+01:00") == "202612172300"
    for invalid in ("2026-12-17T23:00:59Z", "2026-12-17T23:00:00"):
        with pytest.raises(ValueError):
            utc_minute(invalid)
    page = tmp_path / "empty.json"
    page.write_text('{"numberReturned":0,"features":[]}')
    _, n, gaps = forecasts([page], ["202612172300"])
    assert n == 0 and gaps == [["202612172300", None, []]]
