"""Validate and stream the ordered December 18 station members to the second reader.

The caller supplies a descriptor for the externally authenticated archive, a
separate output pipe, a deadline and process supervision. No member is extracted
to the filesystem. Accept the output only on successful pipeline completion.
"""

import gzip
import hashlib
import re
import sys
import tarfile

FRAME = "bb06aa1c5c667652788542a914e5e5540aa73218700967623b6c620a124c57ac"
HEADER = "cd0bbef2416699a678bb83e282869d167be9101e91271a1a0c0b9bb6862270b9"
PAYLOAD = 110_394_943_970
MEMBERS = 12582
CHUNK = 1 << 20


def _check(condition):
    if not condition:
        raise ValueError("unexpected December 18 station archive")


def station_stream(source, destination):
    """Independently recover the ordered member index while feeding bounded blocks."""
    names = set()
    index = hashlib.sha256()
    total = 0
    with gzip.GzipFile(fileobj=source, mode="rb") as gz, tarfile.open(fileobj=gz, mode="r|", bufsize=CHUNK) as archive:
        for i, member in enumerate(archive, 1):
            _check(i <= MEMBERS and member.name not in names)
            names.add(member.name)
            if i == 1:
                _check(member.name == "." and member.isdir() and member.size == 0)
                index.update(b"1\t.\tdir\t0\t-\t-\n")
                continue
            _check(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not member.issparse())
            _check(re.fullmatch(r"\./GHCNh_[A-Za-z0-9_-]{11}_2026\.psv", member.name))
            _check(0 < member.size <= PAYLOAD - total)
            with archive.extractfile(member) as stream:
                header = stream.readline(CHUNK + 1)
                _check(len(header) <= CHUNK and hashlib.sha256(header).hexdigest() == HEADER and len(header) < member.size)
                _check(destination.write(header) == len(header))
                remaining = member.size - len(header)
                while remaining:
                    block = stream.read(min(CHUNK, remaining))
                    _check(block and destination.write(block) == len(block))
                    remaining -= len(block)
                _check(block.endswith(b"\n") and not stream.read(1))
            index.update(f"{i}\t{member.name}\tfile\t{member.size}\t{HEADER}\tLF\n".encode("ascii"))
            total += member.size
        # The streaming tar reader has its own lookahead. Check that too.
        while tail := archive.fileobj.read(CHUNK):
            _check(not tail.strip(b"\0"))
    _check(len(names) == MEMBERS and total == PAYLOAD and index.hexdigest() == FRAME)
    destination.flush()


if __name__ == "__main__":
    station_stream(sys.stdin.buffer, sys.stdout.buffer)
