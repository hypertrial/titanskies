"""Bounded independent decoding and source-coordinate reconciliation for one day."""

import hashlib
import os
import selectors
import signal
import stat
import subprocess
import tarfile
import tempfile
import time
import zlib
from pathlib import Path

import bettong_coordinates

_PINS = {
    "decoder": "627dbf1a98eebd95dfe42c2258337933c8b355aa464913fe5acb764b43f79227",
    "libgcc_s.1.1.dylib": "9183be6718f1abe76cba968ffcb7f792520211aa3927c68eef1388a07360558a",
    "libgfortran.5.dylib": "31647fbfae1a03c6b10b450ef7e92f4ddbef18f61a09059de8ab2f4c0db49b25",
    "libquadmath.0.dylib": "01f1688629e8924f273a1c18716774465c66eca1769bef1fb49b35e810e7d7d8",
}
_CAP = 100_000_000


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _time(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("daily decoder deadline")


def _no_symlinks(path):
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        _require(not stat.S_ISLNK(component.lstat().st_mode), f"symlink: {component}")
    return path


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _digest(path, deadline):
    path = _no_symlinks(path)
    before = path.stat()
    _require(stat.S_ISREG(before.st_mode), f"not a regular file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        _require(_identity(os.fstat(stream.fileno())) == _identity(before), "file replaced before reading")
        while chunk := stream.read(1024 * 1024):
            _time(deadline)
            digest.update(chunk)
        _require(_identity(os.fstat(stream.fileno())) == _identity(before), "file changed during reading")
    _require(_identity(path.stat()) == _identity(before), "file replaced during reading")
    return digest.hexdigest(), _identity(before)


def _run(decoder, packet, output, deadline):
    """Drain both pipes under fixed byte caps, killing the process group on failure."""
    proc = subprocess.Popen(
        [str(decoder), str(packet)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        start_new_session=True,
    )
    counts = {"out": 0, "err": 0}
    selector = selectors.DefaultSelector()
    try:
        selector.register(proc.stdout, selectors.EVENT_READ, "out")
        selector.register(proc.stderr, selectors.EVENT_READ, "err")
        with output.open("xb") as sink:
            while selector.get_map():
                _time(deadline)
                for key, _ in selector.select(min(0.1, max(0, deadline - time.monotonic()))):
                    data = os.read(key.fileobj.fileno(), 65536)
                    if not data:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                        continue
                    kind = key.data
                    counts[kind] += len(data)
                    _require(counts[kind] < (_CAP if kind == "out" else 65536), "decoder output cap")
                    if kind == "out":
                        sink.write(data)
        _time(deadline)
        _require(proc.wait(timeout=max(0.001, deadline - time.monotonic())) == 0, "decoder failed")
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        selector.close()
        for stream in (proc.stdout, proc.stderr):
            if stream and not stream.closed:
                stream.close()


def compare_cycle(day, cycle, raw, decoded, weather, state, deadline, *, independent=None):
    """Compare one decoded stream with raw positions and the ordered weather stream.

    State contains valid/excluded counters, mask_counts, and occurrence/location hashers.
    """
    offsets = bettong_coordinates.positions(raw)
    other = None if independent is None else iter(independent)
    last = -1
    messages = valid = excluded = 0
    for line in decoded:
        _time(deadline)
        _require(len(line) <= 8192 and line.endswith(b"\n"), "decoder line")
        fields = line.split(b" ", 3)
        _require(len(fields) == 4, "decoder format")
        mi, si, mask = map(int, fields[:3])
        payload = fields[3]
        pos = next(offsets, None)
        _require(pos is not None, "extra decoded subset")
        offset, subset, key = pos
        if other is not None and next(other, None) != (offset, line):
            raise ValueError(f"independent decoder mismatch {day}/{cycle}/{offset}/{subset}")
        if offset != last:
            messages += 1
            last = offset
        _require((mi, si) == (messages, subset), "message/subset mismatch")
        masks = state["mask_counts"]
        masks[str(mask)] = masks.get(str(mask), 0) + 1
        prefix = f"{day}|{cycle}|{offset}|{subset}|{mask}|".encode("ascii")
        if mask:
            _require(key is None and payload == b"-\n", "excluded mismatch")
            state["occurrence"].update(prefix + b"excluded\n")
            state["excluded"] += 1
            excluded += 1
            continue
        _require(key is not None, "identity mismatch")
        state["valid"] += 1
        valid += 1
        ordinal = state["valid"]
        original = weather.readline(8193)
        _require(original == payload and payload.startswith((" ".join(key) + " ").encode("ascii")), "weather mismatch")
        state["occurrence"].update(prefix + str(ordinal).encode("ascii") + b"|" + payload)
        state["location"].update(f"{day}|{cycle}|{offset}|{subset}|{ordinal}|{key[0]}|{key[1]}\n".encode("ascii"))
    _require(next(offsets, None) is None, "unread raw subset")
    if other is not None:
        end = object()
        _require(next(other, end) is end, "extra independent subset")
    return {"valid": valid, "excluded": excluded, "messages": messages}


class _ArchiveStream:
    """One bounded gzip member, including its trailer. The caller must drain the tar padding."""

    def __init__(self, handle, deadline):
        self.handle = handle
        self.deadline = deadline
        self.decoder = zlib.decompressobj(31)
        self.total = 0

    def read(self, size):
        _require(0 < size <= 1024 * 1024, "archive read bound")
        while not self.decoder.eof:
            _time(self.deadline)
            data = self.decoder.unconsumed_tail or self.handle.read(256 * 1024)
            _require(data, "truncated archive")
            try:
                block = self.decoder.decompress(data, size)
            except zlib.error as exc:
                raise ValueError("invalid archive") from exc
            self.total += len(block)
            _require(self.total <= 8 * _CAP and not self.decoder.unused_data, "invalid archive extent")
            if block:
                return block
        _require(not self.handle.read(1), "trailing archive data")
        return b""


def _stage_archive(handle, record, names, directory, deadline):
    """Independently traverse one archive once, staging only required cycles."""
    seen = []
    staged = {}
    expanded = _ArchiveStream(handle, deadline)
    staged_size = 0
    with tarfile.open(fileobj=expanded, mode="r|", bufsize=256 * 1024) as source:
        for _ in record["members"]:
            _time(deadline)
            member = source.next()
            _require(member is not None, "missing archive member")
            seen.append(member.name)
            _require(len(seen) <= len(record["members"]), "extra archive member")
            _require(member.isfile() and 0 < member.size < _CAP and not member.sparse, "member cap")
            if member.name not in names:
                continue
            _require(member.name not in staged, "duplicate cycle in archive frame")
            staged_size += member.size
            _require(staged_size <= _CAP, "daily stage cap")
            stream = source.extractfile(member)
            _require(stream is not None, "missing cycle")
            path = directory / names[member.name]
            remaining = member.size
            with path.open("xb") as output:
                while remaining:
                    _time(deadline)
                    chunk = stream.read(min(1024 * 1024, remaining))
                    _require(chunk, "truncated cycle")
                    output.write(chunk)
                    remaining -= len(chunk)
            _require(not stream.read(1), "extra cycle bytes")
            staged[member.name] = path
        # Do not let tarfile consume a corrupt header as an apparent end marker.
        source.fileobj.seek(source.offset)
        padding = 0
        while tail := source.fileobj.read(256 * 1024):
            _time(deadline)
            _require(not tail.strip(b"\0"), "trailing tar data")
            padding += len(tail)
        _require(expanded.decoder.eof and padding >= 1024 and padding % 512 == 0, "missing tar terminator")
    _require(sorted(seen) == sorted(record["members"]) and len(seen) == len(set(seen)), "archive frame")
    _require(set(staged) == set(names), "missing archive cycle")
    return staged


def decode_day(
    record: dict, expected: dict, archive: Path, weather: Path, runtime: Path, scratch: Path, deadline: float, *, second_table=None
) -> dict:
    """Decode one pinned archive, returning an independently comparable receipt."""
    _time(deadline)
    archive, weather, runtime, scratch = map(_no_symlinks, (archive, weather, runtime, scratch))
    day = record["file"][:8]
    _require(len(day) == 8 and day.isascii() and day.isdigit(), "invalid day")
    archive_hash, archive_stat = _digest(archive, deadline)
    weather_hash, weather_stat = _digest(weather, deadline)
    _require(archive_hash == record["sha256"] == expected["archive"] and archive_stat[3] == record["bytes"], "archive pin")
    _require(weather_hash == expected["weather"], "weather pin")
    if second_table is not None:
        import bettong_weather_second as second

        binding = _digest(second_table, deadline)
        _require(binding[0] == second.adpsfc.TABLE_SHA and binding[1][3] < 1_000_000, "dictionary pin")
        with second_table.open("rb") as source_table:
            table_bytes = source_table.read(1_000_000)
        _require(hashlib.sha256(table_bytes).hexdigest() == binding[0], "dictionary changed")
        table = table_bytes.decode("ascii")
    assets = {}
    for name, pin in _PINS.items():
        digest, info = _digest(runtime / name, deadline)
        _require(digest == pin, "decoder asset pin")
        assets[name] = info
    cycles = ["00", "06", "12"] + ([] if day == "20260901" else ["18"])
    state = {"valid": 0, "excluded": 0, "mask_counts": {}, "occurrence": hashlib.sha256(), "location": hashlib.sha256()}
    counts = {}
    with tempfile.TemporaryDirectory(prefix="archive-day-", dir=scratch) as temporary:
        tmp = Path(temporary)
        names = {f"gdas.adpsfc.t{cycle}z.{day}.bufr": cycle for cycle in cycles}
        first_dir = tmp / "first"
        first_dir.mkdir()
        with archive.open("rb") as first, archive.open("rb") as second_handle, weather.open("rb") as text:
            _require(_identity(os.fstat(first.fileno())) == archive_stat, "first archive replaced")
            _require(_identity(os.fstat(second_handle.fileno())) == archive_stat, "second archive replaced")
            primary = _stage_archive(first, record, names, first_dir, deadline)
            secondary = None
            if second_table is not None:
                second_dir = tmp / "second"
                second_dir.mkdir()
                secondary = _stage_archive(second_handle, record, names, second_dir, deadline)
            for name, cycle in names.items():
                _time(deadline)
                packet, output = primary[name], tmp / "decoder.out"
                raw = packet.read_bytes()
                _run(runtime / "decoder", packet, output, deadline)
                with output.open("rb") as decoded:
                    other = None
                    if secondary is not None:
                        separate = secondary[name].read_bytes()
                        _require(separate == raw, "independent cycle bytes")
                        other = second.compiled_rows(separate, table, deadline)
                    counts[cycle] = compare_cycle(day, cycle, raw, decoded, text, state, deadline, independent=other)
                packet.unlink()
                output.unlink()
                if secondary is not None:
                    secondary[name].unlink()
            _require(text.read(1) == b"", "trailing weather")
            _require(_identity(os.fstat(first.fileno())) == archive_stat, "first archive changed")
            _require(_identity(os.fstat(second_handle.fileno())) == archive_stat, "second archive changed")
    result = {
        "day": day,
        "cycles": counts,
        "mask_counts": state["mask_counts"],
        "valid": state["valid"],
        "excluded": state["excluded"],
        "occurrence_sha256": state["occurrence"].hexdigest(),
        "location_sha256": state["location"].hexdigest(),
        "archive": archive_hash,
        "weather": weather_hash,
        "exception": "18 UTC cycle absent" if day == "20260901" else None,
    }
    for field in ("day", "cycles", "mask_counts", "valid", "excluded", "occurrence_sha256", "archive", "weather", "exception"):
        _require(result[field] == expected[field], f"expected {field} mismatch")
    _require(_digest(archive, deadline) == (archive_hash, archive_stat), "archive changed")
    _require(_digest(weather, deadline) == (weather_hash, weather_stat), "weather changed")
    for name, pin in _PINS.items():
        _require(_digest(runtime / name, deadline) == (pin, assets[name]), "decoder asset changed")
    _time(deadline)
    if second_table is not None:
        _require(_digest(second_table, deadline) == binding, "dictionary replaced")
        result["second_table_sha256"] = binding[0]
    return result
