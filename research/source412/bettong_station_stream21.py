"""Stream and index the December 21 station archive without extracting members.

The caller authenticates the compressed archive and supervises the process.
Partial output is invalid unless the entire stream succeeds.
"""

import gzip
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path

HEADER = "cd0bbef2416699a678bb83e282869d167be9101e91271a1a0c0b9bb6862270b9"
FILES = 12581
CHUNK = 1 << 20
LIMIT = 119_999_999_999


def _check(condition):
    if not condition:
        raise ValueError("unexpected December 21 station archive")


class _Bounded:
    def __init__(self, stream):
        self.stream = stream
        self.total = 0

    def read(self, size):
        _check(0 <= size <= CHUNK)
        block = self.stream.read(size)
        self.total += len(block)
        _check(self.total <= LIMIT)
        return block


def station_stream(source, destination, index):
    """Write member payload and ordered TSV index; return counts and digest."""
    names = set()
    digest = hashlib.sha256()
    total = 0

    def write_index(line):
        data = line.encode("ascii")
        _check(index.write(data) == len(data))
        digest.update(data)

    def write_payload(block):
        if destination is not None:
            _check(destination.write(block) == len(block))

    with gzip.GzipFile(fileobj=source, mode="rb") as gz:
        bounded = _Bounded(gz)
        with tarfile.open(fileobj=bounded, mode="r|", bufsize=CHUNK) as archive:
            for i, member in enumerate(archive, 1):
                _check(i <= FILES + 1 and member.name not in names)
                names.add(member.name)
                if i == 1:
                    _check(member.name == "." and member.isdir() and member.size == 0)
                    write_index("1\t.\tdir\t0\t-\t-\n")
                    continue
                _check(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not member.issparse())
                _check(re.fullmatch(r"\./GHCNh_[A-Za-z0-9_-]{11}_2026\.psv", member.name))
                _check(0 < member.size <= LIMIT - total)
                with archive.extractfile(member) as stream:
                    header = stream.readline(CHUNK + 1)
                    _check(len(header) <= CHUNK and hashlib.sha256(header).hexdigest() == HEADER and len(header) < member.size)
                    write_payload(header)
                    remaining = member.size - len(header)
                    while remaining:
                        block = stream.read(min(CHUNK, remaining))
                        _check(bool(block))
                        write_payload(block)
                        remaining -= len(block)
                    _check(block.endswith(b"\n") and not stream.read(1))
                total += member.size
                write_index(f"{i}\t{member.name}\tfile\t{member.size}\t{HEADER}\tLF\n")
            # tarfile consumes the first zero terminator; require the second and
            # reject nonzero trailing data, including concatenated gzip members.
            trailing = 0
            while tail := archive.fileobj.read(CHUNK):
                trailing += len(tail)
                _check(not tail.strip(b"\0"))
            _check(trailing >= 512 and bounded.total % 512 == 0)
        # Exhaust gzip to validate its checksum/trailer even when tar has ended.
        while tail := bounded.read(CHUNK):
            _check(not tail.strip(b"\0"))
    _check(len(names) == FILES + 1)
    index.flush()
    if destination is not None:
        destination.flush()
    return {
        "members": len(names),
        "files": FILES,
        "payload_bytes": total,
        "decompressed_bytes": bounded.total,
        "index_sha256": digest.hexdigest(),
    }


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_absolute():
        raise SystemExit("usage: python -IBS bettong_station_stream21.py /absolute/new-index.tsv")
    with open(sys.argv[1], "xb") as output_index:
        result = station_stream(sys.stdin.buffer, sys.stdout.buffer, output_index)
    print(json.dumps(result, sort_keys=True), file=sys.stderr, flush=True)
