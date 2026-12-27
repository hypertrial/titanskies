"""Focused independent raw census parser checks (no archive required)."""
import subprocess
from pathlib import Path

import tempfile
import unittest

SOURCE = Path(__file__).with_name("bettong_census.cpp")


def table():
    header = ["STATION", "DATE"]
    for name in ["temperature", "wind_speed", "station_level_pressure", "REM", "other"]:
        header.extend([name, *(name + suffix for suffix in ("_Measurement_Code", "_Quality_Code", "_Report_Type", "_Source_Code", "_Source_Station_ID"))])
    header.extend(f"unused_{i}" for i in range(329 - len(header)))
    row = [""] * 329
    row[0:2] = ["ABC", "2026-01-01"]
    for name in ("temperature", "wind_speed", "REM", "other"):
        row[header.index(name + "_Source_Code")] = "412"
    row[header.index("temperature")] = "1.20"
    row[header.index("temperature_Quality_Code")] = "X"
    row[header.index("temperature_Source_Station_ID")] = "native"
    row[header.index("REM")] = '"text|quoted ""yes"""'
    return header, row


def run(binary, text):
    return subprocess.run([str(binary)], input=text, text=True, capture_output=True)


def projection_counts_coordinates_and_quoted_rem(census):
    header, row = table()
    h, r = "|".join(header), "|".join(row)
    result = run(census, f"{h}\n{r}\n{h}\n{r}\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id",
        "1|2|ABC|2026-01-01|temperature|1.20||X||native",
        "1|2|ABC|2026-01-01|wind_speed|||||",
        "2|2|ABC|2026-01-01|temperature|1.20||X||native",
        "2|2|ABC|2026-01-01|wind_speed|||||",
    ]
    assert result.stderr.splitlines() == ["files 2 rows 2", "temperature_Source_Code 2", "wind_speed_Source_Code 2", "station_level_pressure_Source_Code 0", "REM_Source_Code 2", "other_Source_Code 2"]


def rejects_invalid_input(census, fault):
    header, row = table()
    h, r = "|".join(header), "|".join(row)
    if fault == "short": r = "|".join(row[:-1])
    if fault == "extra": r += "|extra"
    if fault == "quote": row[header.index("REM")] = '"bad|quote'; r = "|".join(row)
    if fault == "changed_header":
        changed = header.copy(); changed[-1] = "different"; r += "\n" + "|".join(changed)
    if fault == "duplicate": header[-1] = header[-2]; h = "|".join(header)
    text = f"{h}\n{r}" + ("" if fault == "truncated" else "\n")
    if fault == "before_header": text = r + "\n"
    assert run(census, text).returncode != 0


class CensusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.binary = Path(cls.temp.name) / "census"
        subprocess.run(["c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(SOURCE), "-o", str(cls.binary)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_projection(self):
        projection_counts_coordinates_and_quoted_rem(self.binary)

    def test_multiline_remark_preserves_occurrences_and_empty_lines(self):
        header, row = table()
        row[header.index("REM")] = '"a|b\n\n  c ""quoted"" text"'
        text = "|".join(header) + "\n" + ("|".join(row) + "\n") * 2
        result = run(self.binary, text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([x.split("|")[1] for x in result.stdout.splitlines()[1:]], ["2","2","3","3"])
        self.assertIn("files 1 rows 2", result.stderr)
        for tail in ('"open\n\n', '"open\nSTATION|bad"\n', '"a\nb"bad\n'):
            prefix = "|".join(row[:header.index("REM")]) + "|"
            self.assertNotEqual(run(self.binary, "|".join(header) + "\n" + prefix + tail).returncode, 0)

    def test_quoted_station_name_and_multiline_crlf_with_escaped_quotes(self):
        header, row = table()
        header[-1] = "Station_name"
        row[-1] = '"a | station ""quoted"""'
        row[header.index("REM")] = '"first|piece\r\n\r\nnext ""escaped"" piece"'
        payload = "|".join(header) + "\r\n" + "|".join(row) + "\r\n" + "|".join(row) + "\r\n"
        result = run(self.binary, payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual([line.split("|")[1] for line in lines[1:]], ["2", "2", "3", "3"])
        self.assertIn("files 1 rows 2", result.stderr)

    def test_nul_in_remark_continuation_is_rejected(self):
        header, row = table()
        row[header.index("REM")] = '"first\nsecond\x00part"'
        result = run(self.binary, "|".join(header) + "\n" + "|".join(row) + "\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NUL in record", result.stderr)

    def test_cumulative_multiline_record_limit(self):
        header, row = table()
        row[header.index("REM")] = '"' + ("x" * (1024 * 1024) + "\n") * 17 + '"'
        result = subprocess.run([str(self.binary)], input=("|".join(header) + "\n" + "|".join(row) + "\n"),
                                text=True, capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("record exceeds limit", result.stderr)

    def test_malformed_and_non_rem_quotes_are_rejected(self):
        header, row = table()
        header[-1] = "Station_name"
        for field, value in [("Station_name", '"unfinished'), ("Station_name", '"valid"junk'),
                             ("temperature", '"1.20"'), ("REM", '"closed"junk')]:
            with self.subTest(field=field, value=value):
                changed = row.copy()
                changed[header.index(field)] = value
                result = run(self.binary, "|".join(header) + "\n" + "|".join(changed) + "\n")
                self.assertNotEqual(result.returncode, 0)

    def test_rem_backslash_escaped_quotes_and_backslashes(self):
        header, row = table()
        for remark in (r'"prefix \"LAST\" suffix"', r'"prefix \\\\server \"word\" | suffix"',
                       r'"a \\\"quoted\" | b"'):
            with self.subTest(remark=remark):
                row[header.index("REM")] = remark
                result = run(self.binary, "|".join(header) + "\n" + "|".join(row) + "\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("files 1 rows 1", result.stderr)
                self.assertIn("1|2|ABC|2026-01-01|temperature|1.20||X||native", result.stdout)

    def test_backslash_escape_is_restricted_and_malformed_endings_fail(self):
        header, row = table()
        header[-1] = "Station_name"
        cases = [("REM", r'"prefix \"unfinished'), ("REM", r'"prefix \"'),
                 ("REM", r'"closed"trailing'), ("Station_name", r'"station \"name\""'),
                 ("temperature", r'"1\"2"')]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                changed = row.copy()
                changed[header.index(field)] = value
                result = run(self.binary, "|".join(header) + "\n" + "|".join(changed) + "\n")
                self.assertNotEqual(result.returncode, 0)

    def test_members_physical_lengths_and_default_output(self):
        header, row = table()
        row[0] = "Abc-Def_123"
        row[header.index("REM")] = '"first|line\r\n\r\nnext ""escaped"""'
        first = ("|".join(header) + "\r\n" + "|".join(row) + "\r\n" + "|".join(row) + "\r\n").encode()
        row[0] = "xyZ_123-abc"
        second = ("|".join(header) + "\n" + "|".join(row) + "\n").encode()
        payload = first + second
        checked = subprocess.run([str(self.binary), "--members"], input=payload, capture_output=True, timeout=10)
        default = subprocess.run([str(self.binary)], input=payload, capture_output=True, timeout=10)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertEqual(checked.stdout, default.stdout)
        members = [line for line in checked.stderr.splitlines() if line.startswith(b"member\t")]
        self.assertEqual(members, [f"member\t1\t{len(first)}\tAbc-Def_123".encode(),
                                   f"member\t2\t{len(second)}\txyZ_123-abc".encode()])
        self.assertNotIn(b"member\t", default.stderr)

    def test_members_reject_mixed_invalid_and_truncated_records(self):
        header, row = table()
        h = "|".join(header) + "\n"
        row[0] = "Abc-Def_123"
        good = "|".join(row) + "\n"
        for station in ("short", "A" * 12, "Abc/Def_123", "Abc Def_123", "ébc-Def_123"):
            with self.subTest(station=station):
                changed = row.copy()
                changed[0] = station
                result = subprocess.run([str(self.binary), "--members"], input=h + "|".join(changed) + "\n",
                                        text=True, capture_output=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
        changed = row.copy()
        changed[0] = "xyZ_123-abc"
        for payload in (h + good + "|".join(changed) + "\n", h + good[:-1], h + good + "bad\n"):
            result = subprocess.run([str(self.binary), "--members"], input=payload, text=True, capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)

    def test_invalid(self):
        for fault in ("short", "extra", "quote", "truncated", "changed_header", "before_header", "duplicate"):
            with self.subTest(fault=fault):
                rejects_invalid_input(self.binary, fault)


class BufferedBoundaryTests(unittest.TestCase):
    """Compile an isolated copy of the current buffered parser."""

    @classmethod
    def setUpClass(cls):
        import shutil

        cls.temp = tempfile.TemporaryDirectory()
        scratch = Path(cls.temp.name)
        source = SOURCE
        copy = scratch / "buffered.cpp"
        shutil.copyfile(source, copy)
        cls.binary = scratch / "buffered"
        subprocess.run(["c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", str(copy), "-o", str(cls.binary)], check=True, timeout=60)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_split_at_one_mebibyte_and_crlf(self):
        header, row = table()
        # Put the end of the quoted REM and its closing delimiter across the read boundary.
        prefix = ("|".join(header) + "\r\n" + "|".join(row[:header.index("REM")]) + "|").encode()
        row[header.index("REM")] = '"' + "x" * ((1 << 20) - len(prefix) - 1) + '"'
        payload = ("|".join(header) + "\r\n" + "|".join(row) + "\r\n").encode()
        self.assertEqual(payload[(1 << 20) - 1:(1 << 20) + 1], b'x"')
        done = subprocess.run([str(self.binary)], input=payload, capture_output=True, timeout=15)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(b"1|2|ABC|2026-01-01|temperature|1.20||X||native\n", done.stdout)
        self.assertIn(b"files 1 rows 1\n", done.stderr)

    def test_oversized_unterminated_record_refused_while_writer_remains_open(self):
        import threading

        process = subprocess.Popen([str(self.binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        release = threading.Event()
        wrote = threading.Event()

        def writer():
            try:
                process.stdin.write(b"x" * (16 * 1024 * 1024 + 1))
                process.stdin.flush()
                wrote.set()
                release.wait(15)
            except (BrokenPipeError, OSError):
                pass

        thread = threading.Thread(target=writer, daemon=True)
        thread.start()
        try:
            self.assertNotEqual(process.wait(timeout=15), 0)
            self.assertTrue(wrote.wait(2), "writer did not deliver the oversized record")
            self.assertFalse(release.is_set())
            self.assertIn(b"record exceeds limit", process.stderr.read())
        finally:
            release.set()
            thread.join(timeout=5)
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()
        self.assertFalse(thread.is_alive())

    def test_read_failure_is_not_eof(self):
        import os

        fd = os.open(self.temp.name, os.O_RDONLY)
        try:
            done = subprocess.run([str(self.binary)], stdin=fd, capture_output=True, timeout=15)
        finally:
            os.close(fd)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(b"failed input", done.stderr)


if __name__ == "__main__":
    unittest.main()
