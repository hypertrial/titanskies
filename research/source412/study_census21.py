"""Reconcile both December 21 station decoders against the retained census.

Run under the local study monitor with bounded output files. This authenticates
the retained archive and resulting census, not the original transfer.
"""

import hashlib
import json
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

from research.source412.study import _regular

ARCHIVE = "0fcb46473842fb359637d888bacf99c0f38416e9edf8e64a0dc03995769881b5"
CENSUS = "90a7990da49812335f8d246b2d8a2a0590d7948ade0e53b463f3c7c3b2d9984a"
COUNTS = "fbf44aac72d40c4ec8a199e55061372a5f78b7a0fc0be022becf3165f53199c7"
HEADER = "cd0bbef2416699a678bb83e282869d167be9101e91271a1a0c0b9bb6862270b9"
SIZE = 4_057_826_274
FILES = 12_581


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _left(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("December 21 census deadline")
    return remaining


def _small(path, limit):
    with _regular(path) as stream:
        raw = stream.read(limit + 1)
    _need(len(raw) <= limit, "oversized station receipt")
    return raw


def _check_members(index, receipt, first, second, counts):
    _need(index.endswith(b"\n") and receipt["index_sha256"] == hashlib.sha256(index).hexdigest(), "member index")
    lines = index.decode("ascii").split("\n")
    _need(len(lines) == FILES + 2 and lines[0] == "1\t.\tdir\t0\t-\t-", "station frame")
    names = set()
    total = 0
    expected = bytearray()
    for i, line in enumerate(lines[1:-1], 1):
        number, name, kind, size, header, ending = line.split("\t")
        match = re.fullmatch(r"\./GHCNh_([A-Za-z0-9_-]{11})_2026\.psv", name)
        _need(match and name not in names and number == str(i + 1), "member identity")
        _need(kind == "file" and header == HEADER and ending == "LF" and re.fullmatch("[1-9][0-9]{0,9}", size), "member fields")
        names.add(name)
        total += int(size)
        expected.extend(f"member\t{i}\t{size}\t{match[1]}\n".encode("ascii"))
    _need(receipt["members"] == FILES + 1 and receipt["files"] == FILES and receipt["payload_bytes"] == total, "member totals")
    _need(total < receipt["decompressed_bytes"] < 120_000_000_000, "archive size")
    _need(hashlib.sha256(counts).hexdigest() == COUNTS, "edition field totals")
    _need(first == second == expected + counts, "station order, lengths or field counts")
    return hashlib.sha256(expected).hexdigest()


def _decode(archive, command, reader, folder, name, deadline):
    env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin"}
    with _regular(archive) as source, (folder / f"{name}.extract").open("xb") as err, (folder / f"{name}.counts").open("xb") as log:
        children = []
        try:
            _left(deadline)
            extractor = subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE, stderr=err, env=env)
            children.append(extractor)
            decoder = subprocess.Popen([reader, "--members"], stdin=extractor.stdout, stdout=subprocess.PIPE, stderr=log, env=env)
            children.append(decoder)
            extractor.stdout.close()
            digest = hashlib.sha256()
            length = 0
            with decoder.stdout as stream:
                while True:
                    if not select.select([stream], [], [], _left(deadline))[0]:
                        raise TimeoutError("station decoder stalled")
                    chunk = os.read(stream.fileno(), 1 << 20)
                    if not chunk:
                        break
                    length += len(chunk)
                    _need(length <= SIZE, "oversized station census")
                    digest.update(chunk)
            for child in children:
                _need(child.wait(timeout=_left(deadline)) == 0, "station decoder failed")
            _need(length == SIZE and digest.hexdigest() == CENSUS, "station census differs")
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                if child.stdout is not None:
                    child.stdout.close()
                child.wait()


def run(data, evidence, output, *, deadline):
    """Stream two station reads, then reconcile every member and both census digests."""
    src = Path(__file__).resolve().parent
    workspace = src.parents[2]
    _need(data == workspace / "titanskies-data" and evidence == workspace / "output/bettong-412-02", "unexpected roots")
    parent = output.parent
    info = parent.lstat()
    _need(
        evidence in output.parents
        and parent.resolve(strict=True) == parent
        and parent.is_dir()
        and info.st_uid == os.geteuid()
        and not info.st_mode & 0o077,
        "expected private parent",
    )
    _need(output.name not in ("", ".", ".."), "invalid destination")
    archive = data / "verified/ghcnh-20261221.tar.gz"
    counts = data / "source412-v2/21.log"
    tar = Path("/usr/bin/bsdtar")
    feeder = src / "bettong_station_stream21.py"
    first, second = evidence / "member02/reader", evidence / "second03/reader"
    pins = {
        tar: "ba9359d6adfec4f5271199a6148b5f526204ab867779bf356bc5ac241945fcb1",
        src / "bettong_census.cpp": "548a086762bc6da02e9365a8f2daa512f4a479ae35db29bc39b61a6c0fd37243",
        src / "bettong_station_second.c": "84ff3bfe4463df4132bda507a9e55fc96747140abb834e16c310665006184c42",
        first: "f5b12db8da459d118584a32006cd25caecd02847bf836670db19b99ba7905e3f",
        second: "02a0ffdfa60a4111d4193adab78a009395227daef0c192df68b2fcf1627b6bde",
        feeder: "15f4105784c7d68bb6aef4d72000a79630a7d35860cf3bca9990c9ce7d521dd9",
        archive: ARCHIVE,
        data / "source412-v2/21.psv": CENSUS,
        counts: COUNTS,
    }

    def check():
        identities = {}
        for path, digest in pins.items():
            _left(deadline)
            _need(path.resolve(strict=True) == path, "noncanonical census input")
            with _regular(path) as stream:
                st = os.fstat(stream.fileno())
                _need(st.st_nlink == 1 and hashlib.file_digest(stream, "sha256").hexdigest() == digest, f"input drift: {path.name}")
                identities[path] = (st.st_dev, st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)
        return identities

    output.mkdir(mode=0o700)
    before = check()
    index = output / "members.tsv"
    _decode(archive, [tar, "-xOzf", "-"], first, output, "primary", deadline)
    _need(not _small(output / "primary.extract", 0), "unexpected tar diagnostics")
    _decode(archive, [sys.executable, "-IBS", feeder, index], second, output, "secondary", deadline)
    receipt = json.loads(_small(output / "secondary.extract", 4096))
    boundaries = _check_members(
        _small(index, 2_000_000),
        receipt,
        _small(output / "primary.counts", 1_000_000),
        _small(output / "secondary.counts", 1_000_000),
        _small(counts, 4096),
    )
    _need(check() == before, "census inputs changed")
    _left(deadline)
    return dict(
        edition="2026-12-21",
        diagnostic=True,
        qualified=False,
        scope="station census only",
        readers=2,
        rows=203_093_335,
        archive=ARCHIVE,
        census=CENSUS,
        census_bytes=SIZE,
        counts=COUNTS,
        member_log=boundaries,
        assets={p.name if p != second else "second-reader": h for p, h in pins.items()},
        **receipt,
    )
