"""Synthetic independent cycle reconciliation and decoder limits."""

import hashlib
import importlib.util
import io
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def module(monkeypatch):
    stub = SimpleNamespace(positions=lambda raw: iter(raw))
    monkeypatch.setitem(sys.modules, "bettong_coordinates", stub)
    spec = importlib.util.spec_from_file_location("archive_day_test", Path(__file__).with_name("bettong_archive_day.py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def state():
    return {"valid": 0, "excluded": 0, "mask_counts": {}, "occurrence": hashlib.sha256(), "location": hashlib.sha256()}


def test_exact_comparison_preserves_ordinals_masks_and_hashes(module):
    raw = [(0, 1, ("12345", "202601010000")), (0, 2, None), (70, 1, ("12345", "202601010100"))]
    first, last = b"12345 202601010000 value\n", b"12345 202601010100 value\n"
    decoded = [b"1 1 0 " + first, b"1 2 3 -\n", b"2 1 0 " + last]
    result_state = state()
    result = module.compare_cycle("20260101", "00", raw, decoded, io.BytesIO(first + last), result_state, time.monotonic() + 5)
    assert result == {"valid": 2, "excluded": 1, "messages": 2}
    assert result_state["mask_counts"] == {"0": 2, "3": 1}
    assert (
        result_state["location"].hexdigest()
        == hashlib.sha256(b"20260101|00|0|1|1|12345|202601010000\n20260101|00|70|1|2|12345|202601010100\n").hexdigest()
    )
    assert (
        result_state["occurrence"].hexdigest()
        == hashlib.sha256(b"20260101|00|0|1|0|1|" + first + b"20260101|00|0|2|3|excluded\n" + b"20260101|00|70|1|0|2|" + last).hexdigest()
    )


@pytest.mark.parametrize(
    "decoded,raw,weather",
    [
        ([b"1 1 0 12345 202601010000 value"], [(0, 1, ("12345", "202601010000"))], b"12345 202601010000 value\n"),
        ([b"garbage\n"], [(0, 1, ("12345", "202601010000"))], b""),
        ([b"1 2 0 12345 202601010000 value\n"], [(0, 1, ("12345", "202601010000"))], b"12345 202601010000 value\n"),
        ([b"1 1 0 12345 202601010000 changed\n"], [(0, 1, ("12345", "202601010000"))], b"12345 202601010000 value\n"),
        ([b"1 1 1 -\n"], [(0, 1, ("12345", "202601010000"))], b""),
        ([b"1 1 0 12345 202601010000 value\n"], [], b"12345 202601010000 value\n"),
        ([], [(0, 1, ("12345", "202601010000"))], b""),
        ([b"1 1 0 " + b"x" * 8192 + b"\n"], [(0, 1, ("12345", "202601010000"))], b""),
    ],
)
def test_malformed_missing_extra_and_disagreeing_subsets_refused(module, decoded, raw, weather):
    with pytest.raises(ValueError):
        module.compare_cycle("20260101", "00", raw, decoded, io.BytesIO(weather), state(), time.monotonic() + 5)


def test_cycle_deadline_is_enforced(module):
    with pytest.raises(TimeoutError):
        module.compare_cycle("20260101", "00", [(0, 1, None)], [b"1 1 1 -\n"], io.BytesIO(), state(), time.monotonic() - 1)


def decoder(tmp_path, script):
    path = tmp_path / "decoder"
    path.write_text("#!" + str(Path(sys.executable).resolve()) + "\n" + script)
    path.chmod(0o700)
    packet = tmp_path / "packet"
    packet.write_bytes(b"input")
    return path, packet


def test_decoder_stdout_and_stderr_caps_fail_closed(module, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_CAP", 64)
    for i, script in enumerate(("import os; os.write(1, b'x'*64)\n", "import os; os.write(2, b'x'*65536)\n")):
        program, packet = decoder(tmp_path, script)
        with pytest.raises(ValueError, match="output cap"):
            module._run(program, packet, tmp_path / f"out{i}", time.monotonic() + 5)


def test_decoder_deadline_kills_process_group(module, tmp_path):
    pidfile = tmp_path / "pid"
    program, packet = decoder(tmp_path, f"import os,time; open({str(pidfile)!r},'w').write(str(os.getpid())); time.sleep(20)\n")
    with pytest.raises(TimeoutError):
        module._run(program, packet, tmp_path / "out", time.monotonic() + 0.5)
    pid = int(pidfile.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_decoder_success_below_cap_and_nonzero_exit(module, tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_CAP", 64)
    program, packet = decoder(tmp_path, "import os; os.write(1, b'x'*63)\n")
    output = tmp_path / "valid"
    module._run(program, packet, output, time.monotonic() + 5)
    assert output.read_bytes() == b"x" * 63
    program, packet = decoder(tmp_path, "raise SystemExit(4)\n")
    with pytest.raises(ValueError, match="decoder failed"):
        module._run(program, packet, tmp_path / "failed", time.monotonic() + 5)


def test_independent_cycle_agrees_on_every_line_including_exclusion(module):
    raw = [(0, 1, ("12345", "202601010000")), (0, 2, None), (70, 1, ("12345", "202601010100"))]
    first, last = b"12345 202601010000 value\n", b"12345 202601010100 value\n"
    lines = [b"1 1 0 " + first, b"1 2 3 -\n", b"2 1 0 " + last]
    independent = [(0, lines[0]), (0, lines[1]), (70, lines[2])]
    state_data = state()
    result = module.compare_cycle(
        "20260101", "00", raw, lines, io.BytesIO(first + last), state_data, time.monotonic() + 5, independent=iter(independent)
    )
    assert result == {"valid": 2, "excluded": 1, "messages": 2}
    assert state_data["mask_counts"] == {"0": 2, "3": 1}


@pytest.mark.parametrize("fault", ["missing", "extra", "offset", "line", "excluded", "order"])
def test_independent_cycle_disagreement_or_incomplete_eof_refused(module, fault):
    raw = [(0, 1, ("12345", "202601010000")), (0, 2, None), (70, 1, ("12345", "202601010100"))]
    first, last = b"12345 202601010000 value\n", b"12345 202601010100 value\n"
    lines = [b"1 1 0 " + first, b"1 2 3 -\n", b"2 1 0 " + last]
    independent = [(0, lines[0]), (0, lines[1]), (70, lines[2])]
    if fault == "missing":
        independent.pop()
    elif fault == "extra":
        independent.append(independent[-1])
    elif fault == "offset":
        independent[0] = (1, lines[0])
    elif fault == "line":
        independent[0] = (0, lines[0].replace(b"value", b"changed"))
    elif fault == "excluded":
        independent[1] = (0, b"1 2 1 -\n")
    else:
        independent.reverse()
    with pytest.raises(ValueError):
        module.compare_cycle(
            "20260101", "00", raw, lines, io.BytesIO(first + last), state(), time.monotonic() + 5, independent=iter(independent)
        )


def make_archive(path, members):
    import tarfile

    with tarfile.open(path, "w:gz") as archive:
        for name, payload in members:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))


def test_fresh_reread_exact_bytes_and_duplicate_or_truncated_archive(module, tmp_path):
    name = "gdas.adpsfc.t00z.20260901.bufr"
    archive = tmp_path / "archive.tar.gz"
    make_archive(archive, [(name, b"small packet")])
    record = {"members": [name]}

    def read_one(inventory):
        import tempfile

        with tempfile.TemporaryDirectory(dir=tmp_path) as directory, archive.open("rb") as stream:
            return module._stage_archive(stream, inventory, {name: "00"}, Path(directory), time.monotonic() + 5)[name].read_bytes()

    assert read_one(record) == b"small packet"
    make_archive(archive, [(name, b"first"), (name, b"second")])
    with pytest.raises(ValueError, match="frame"):
        read_one({"members": [name, name]})
    make_archive(archive, [(name, b"small packet")])
    raw = archive.read_bytes()
    archive.write_bytes(raw[: len(raw) // 2])
    with pytest.raises((ValueError, OSError, EOFError)):
        read_one(record)


def test_reread_difference_refused_before_second_bit_decoder(module, tmp_path, monkeypatch):
    day = "20260901"
    names = [f"gdas.adpsfc.t{cycle}z.{day}.bufr" for cycle in ("00", "06", "12")]
    archive = tmp_path / "archive.tar.gz"
    make_archive(archive, [(name, b"packet") for name in names])
    weather = tmp_path / "weather"
    weather.write_bytes(b"")
    table = tmp_path / "dictionary"
    table.write_bytes(b"synthetic dictionary")
    table_pin = hashlib.sha256(table.read_bytes()).hexdigest()
    second = SimpleNamespace(
        adpsfc=SimpleNamespace(TABLE_SHA=table_pin), compiled_rows=lambda *args: pytest.fail("bit decoder must not run for changed bytes")
    )
    monkeypatch.setitem(sys.modules, "bettong_weather_second", second)
    monkeypatch.setattr(module, "_PINS", {})
    monkeypatch.setattr(module, "_run", lambda decoder, packet, output, deadline: output.write_bytes(b""))
    original = module._stage_archive
    calls = []

    def reread(stream, record, mapping, directory, deadline):
        staged = original(stream, record, mapping, directory, deadline)
        if directory.name == "second":
            raw = staged[names[0]].read_bytes()
            calls.append(raw)
            staged[names[0]].write_bytes(raw + b"changed")
        return staged

    monkeypatch.setattr(module, "_stage_archive", reread)
    record = {
        "file": day + ".tar.gz",
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "bytes": archive.stat().st_size,
        "members": names,
    }
    expected = {"archive": record["sha256"], "weather": hashlib.sha256(b"").hexdigest()}
    with pytest.raises(ValueError, match="independent cycle bytes"):
        module.decode_day(record, expected, archive, weather, tmp_path, tmp_path, time.monotonic() + 5, second_table=table)
    assert calls == [b"packet"]


@pytest.mark.parametrize("damage", ["truncated_crc", "bad_crc", "appended", "second_member"])
def test_streaming_archive_checks_physical_eof(module, tmp_path, damage):
    import gzip

    path = tmp_path / "test.gz"
    make_archive(path, [("cycle", b"packet")])
    data = path.read_bytes()
    damaged = {
        "truncated_crc": data[:-3],
        "bad_crc": data[:-8] + bytes([data[-8] ^ 1]) + data[-7:],
        "appended": data + b"x",
        "second_member": data + gzip.compress(b""),
    }
    with pytest.raises(ValueError):
        module._stage_archive(io.BytesIO(damaged[damage]), {"members": ["cycle"]}, {"cycle": "00"}, tmp_path, time.monotonic() + 3)


def test_corrupt_first_end_block_with_valid_gzip_checksum(module, tmp_path):
    import gzip

    path = tmp_path / "test.gz"
    make_archive(path, [("cycle", b"packet")])
    data = bytearray(gzip.decompress(path.read_bytes()))
    assert not any(data[1024:])
    data[1024] = 1
    with pytest.raises(ValueError, match="trailing tar data"):
        module._stage_archive(io.BytesIO(gzip.compress(data)), {"members": ["cycle"]}, {"cycle": "00"}, tmp_path, time.monotonic() + 3)
