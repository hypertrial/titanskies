"""Recompute the December 18 station census from a retained or portable archive.

This checks the census projection and coordinates only. The caller must enforce
writer exclusion, pin the installed runtime and supervise the whole process tree.
"""

import hashlib
import math
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import time
from concurrent.futures import CancelledError
from contextlib import ExitStack
from pathlib import Path

ARCHIVE = "5d638bac51b4745fca1341edec0cad770ec8a0a3c05613a120d89780a6c464a6"
ARCHIVE_NAME = "ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz"
MEMBERS = "bb06aa1c5c667652788542a914e5e5540aa73218700967623b6c620a124c57ac"
HEADER = "cd0bbef2416699a678bb83e282869d167be9101e91271a1a0c0b9bb6862270b9"
CENSUS = "0693656527e9eddad95ea8b6708680fe5dfd1d4b47f62ad86f2f210e00950587"
COUNTS = "b62e40061ca4e70f6744489d6a7f018f83679603a5387603f0da23b5bd9697c4"
SOURCE = "548a086762bc6da02e9365a8f2daa512f4a479ae35db29bc39b61a6c0fd37243"
READER = "f5b12db8da459d118584a32006cd25caecd02847bf836670db19b99ba7905e3f"
TAR = "ba9359d6adfec4f5271199a6148b5f526204ab867779bf356bc5ac241945fcb1"
TAR_PATH = Path("/usr/bin/bsdtar")
CENSUS_SIZE = 4_013_602_323


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _remaining(deadline, cancel=None):
    if cancel is not None and cancel.is_set():
        raise CancelledError()
    if type(deadline) not in (int, float) or not math.isfinite(deadline) or (left := deadline - time.monotonic()) <= 0:
        raise TimeoutError("census deadline")
    return left


def _expected(raw, cancel=None):
    """Derive exact member boundaries from the independently pinned archive traversal."""
    _need(hashlib.sha256(raw).hexdigest() == MEMBERS and raw.endswith(b"\n"), "member index digest")
    lines = raw.decode("ascii").splitlines()
    _need(len(lines) == 12582 and lines[0] == "1\t.\tdir\t0\t-\t-", "station frame")
    result = bytearray()
    seen = set()
    total = 0
    for ordinal, line in enumerate(lines[1:], 1):
        if cancel is not None and cancel.is_set():
            raise CancelledError()
        number, name, kind, length, header, ending = line.split("\t")
        match = re.fullmatch(r"\./GHCNh_([A-Za-z0-9_-]{11})_2026\.psv", name)
        _need(match and name not in seen and number == str(ordinal + 1), "station member identity")
        _need(kind == "file" and header == HEADER and ending == "LF" and re.fullmatch("[1-9][0-9]{0,9}", length), "member fields")
        seen.add(name)
        total += int(length)
        result.extend(f"member\t{ordinal}\t{length}\t{match[1]}\n".encode("ascii"))
    _need(total == 110_394_943_970, "archive payload")
    return bytes(result)


def _pipeline(fd, reader, expected, deadline, *, feeder=None, cancel=None):
    options = dict(env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    children = []
    digest = hashlib.sha256()
    size = 0
    log = bytearray()
    with ExitStack() as stack:
        try:
            _remaining(deadline, cancel)
            command = [str(TAR_PATH), "-xOzf", "-"] if feeder is None else [sys.executable, "-IBS", str(feeder)]
            tar = subprocess.Popen(command, stdin=fd, **options)
            children.append(tar)
            stack.callback(tar.stdout.close)
            stack.callback(tar.stderr.close)
            process = subprocess.Popen([str(reader), "--members"], stdin=tar.stdout, **options)
            children.append(process)
            tar.stdout.close()
            stack.callback(process.stdout.close)
            stack.callback(process.stderr.close)
            selector = stack.enter_context(selectors.DefaultSelector())
            for stream in (tar.stderr, process.stdout, process.stderr):
                selector.register(stream, selectors.EVENT_READ)
            while selector.get_map():
                for key, _ in selector.select(min(_remaining(deadline, cancel), 0.1) if cancel is not None else _remaining(deadline)):
                    chunk = os.read(key.fd, 1 << 20)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    elif key.fileobj is process.stdout:
                        size += len(chunk)
                        _need(size <= CENSUS_SIZE, "excess census output")
                        digest.update(chunk)
                    elif key.fileobj is process.stderr:
                        log.extend(chunk)
                        _need(len(log) <= len(expected) + 1904, "excess member log")
                    else:
                        raise ValueError("archive decoder reported a diagnostic")
            for child in children:
                while True:
                    timeout = _remaining(deadline, cancel)
                    try:
                        status = child.wait(timeout=min(timeout, 0.1) if cancel is not None else timeout)
                        break
                    except subprocess.TimeoutExpired:
                        if cancel is None:
                            raise
                _need(status == 0, "source decoder failed")
        finally:
            for child in children:
                if child.poll() is None:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            for child in children:
                child.wait()
    _need(size == CENSUS_SIZE and digest.hexdigest() == CENSUS, "census bytes")
    _need(len(log) == len(expected) + 1904 and log.startswith(expected), "physical member order")
    _need(hashlib.sha256(log[len(expected) :]).hexdigest() == COUNTS, "source field counts")


def _pin(stream, path, expected, size, deadline, cancel=None):
    _remaining(deadline, cancel)
    fd = stream.fileno()
    info = os.fstat(fd)
    _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == size, "file identity")
    digest = hashlib.sha256()
    offset = 0
    while offset < size:
        _remaining(deadline, cancel)
        block = os.pread(fd, min(1 << 20, size - offset), offset)
        _need(block, "short input")
        digest.update(block)
        offset += len(block)
    _need(not os.pread(fd, 1, size) and digest.hexdigest() == expected, "input digest")
    identity = (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size)
    for check in (os.fstat(fd), path.lstat()):
        _need((check.st_dev, check.st_ino, check.st_ctime_ns, check.st_mtime_ns, check.st_size) == identity, "input changed")
    _remaining(deadline, cancel)
    return identity


def replay(archive, reader, index, *, deadline, cancel=None):
    """Match the December 18 census and all member positions without materializing another census."""
    _remaining(deadline, cancel)
    reader = Path(reader)
    with ExitStack() as stack:
        inputs = []

        def hold(path, pin, size):
            path = Path(path)
            _need(path.resolve(strict=True) == path, "noncanonical census path")
            stream = stack.enter_context(open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK | os.O_NOFOLLOW)))
            identity = _pin(stream, path, pin, size, deadline, **({"cancel": cancel} if cancel is not None else {}))
            inputs.append((stream, path, pin, size, identity))
            return stream

        hold(TAR_PATH, TAR, 421904)
        hold(Path(__file__).absolute().with_name("bettong_census.cpp"), SOURCE, 9858)
        hold(reader, READER, 57736)
        index_file = hold(index, MEMBERS, 1450373)
        expected = _expected(index_file.read(1450374), **({"cancel": cancel} if cancel is not None else {}))
        source = hold(archive, ARCHIVE, 4889384528)
        _pipeline(source.fileno(), reader, expected, deadline, **({"cancel": cancel} if cancel is not None else {}))
        for stream, path, pin, size, identity in reversed(inputs):
            current = _pin(stream, path, pin, size, deadline, **({"cancel": cancel} if cancel is not None else {}))
            _need(current == identity, "census input changed")
        _remaining(deadline, cancel)
    return dict(
        schema="source412.raw-census/1",
        edition="2026-12-18",
        archive=ARCHIVE,
        members=MEMBERS,
        member_log=hashlib.sha256(expected).hexdigest(),
        files=12581,
        rows=202167985,
        decoder=READER,
        source=SOURCE,
        extractor=TAR,
        census=CENSUS,
        census_bytes=CENSUS_SIZE,
        counts=COUNTS,
    )


def replay_portable(directory, ledger, trusted, reader, index, *, deadline):
    from bettong_sources import portable_paths

    mapping = portable_paths(directory, ledger, trusted, deadline=deadline)
    archive = mapping[("GHCNh", ARCHIVE_NAME)]
    _need(archive.name == ARCHIVE, "wrong census edition")
    receipt = replay(archive, reader, index, deadline=deadline)
    _need(portable_paths(directory, ledger, trusted, deadline=deadline) == mapping, "portable sources changed")
    return {**receipt, "source_manifest": trusted}


def second_census(archive, reader, index, *, assets, deadline, cancel=None):
    """Check a separately pinned station reader against the complete original byte commitments.

    The supervisor pins the interpreter, standard library and three assets before
    launch and excludes writers. This does not independently select study targets.
    """
    _remaining(deadline, cancel)
    assets = {name: dict(record) for name, record in assets.items()}
    archive, reader, index = map(Path, (archive, reader, index))
    folder = Path(__file__).absolute().parent
    feeder = folder / "bettong_station_stream.py"
    source = folder / "bettong_station_second.c"
    _need(set(assets) == {"reader", "source", "feeder"}, "second census inventory")
    with ExitStack() as stack:
        held = []

        def hold(path, pin, size):
            _need(path.is_absolute() and path.resolve(strict=True) == path, "noncanonical census path")
            stream = stack.enter_context(open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK | os.O_NOFOLLOW)))
            identity = _pin(stream, path, pin, size, deadline, **({"cancel": cancel} if cancel is not None else {}))
            _need(all(old[-1][:2] != identity[:2] for old in held), "aliased census input")
            held.append((stream, path, pin, size, identity))
            return stream

        for key, path in (("reader", reader), ("source", source), ("feeder", feeder)):
            item = assets[key]
            _need(set(item) == {"bytes", "sha256"} and type(item["bytes"]) is int and 0 < item["bytes"] <= 1_000_000, "reader asset")
            _need(re.fullmatch("[a-f0-9]{64}", item["sha256"]), "reader pin")
            hold(path, item["sha256"], item["bytes"])
        _need(assets["reader"]["sha256"] != READER and assets["source"]["sha256"] != SOURCE, "reused first reader")
        expected = _expected(hold(index, MEMBERS, 1450373).read(1450374), **({"cancel": cancel} if cancel is not None else {}))
        raw = hold(archive, ARCHIVE, 4889384528)
        _pipeline(raw.fileno(), reader, expected, deadline, feeder=feeder, **({"cancel": cancel} if cancel is not None else {}))
        for stream, path, pin, size, identity in reversed(held):
            current = _pin(stream, path, pin, size, deadline, **({"cancel": cancel} if cancel is not None else {}))
            _need(current == identity, "second census input changed")
        _remaining(deadline, cancel)
    return dict(
        schema="source412.second-census/1",
        archive=ARCHIVE,
        members=MEMBERS,
        files=12581,
        rows=202167985,
        member_log=hashlib.sha256(expected).hexdigest(),
        census=CENSUS,
        census_bytes=CENSUS_SIZE,
        counts=COUNTS,
        assets=assets,
    )
