"""Scan raw NC000101 packets independently of the SQL location index."""

import hashlib
import io
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

D = Path("../titanskies-data")
A = D / "station-audit"


def day(job):
    stamp, cycles, digest, _ = job
    raw = (D / f"radius/raw/{stamp}.tar.gz").read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(stamp)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        items = {m.name: archive.extractfile(m).read() for m in archive if m.name.startswith("gdas.adpsfc.") and m.name.endswith(".bufr")}
    if len(items) != int(cycles):
        raise ValueError(stamp)
    result = []
    left = 0
    for name, b in sorted(items.items()):
        pos = 0
        while (i := b.find(b"BUFR", pos)) >= 0:
            pos = i + int.from_bytes(b[i + 4 : i + 7], "big")
            if pos <= i or b[pos - 4 : pos] != b"7777":
                raise ValueError(name)
            if b[i + 17] != 101:
                continue
            h = i + 8 + int.from_bytes(b[i + 8 : i + 11], "big")
            if b[i + 15] & 128:
                h += int.from_bytes(b[h : h + 3], "big")
            section = h + int.from_bytes(b[h : h + 3], "big")
            if b"\xf3\x33" not in b[h + 7 : section]:
                continue
            if b[i + 7] != 3 or b[h + 6] & 64:
                raise ValueError("profile")
            offset = section + 4
            for index in range(int.from_bytes(b[h + 4 : h + 6], "big")):
                n = b[offset] * 256 + b[offset + 1]
                if n < 6 or offset + n > pos - 4:
                    raise ValueError("boundary")
                if b[offset + 2] == 52 and b[offset + 3] == 211 and b[offset + 4] < 128:
                    if left:
                        raise ValueError("overlap")
                    left = 26
                if left:
                    result.append((name, i, index + 1, b[offset : offset + n]))
                    left -= 1
                offset += n
    if left:
        raise ValueError("incomplete")
    return result


if __name__ == "__main__":
    jobs = sorted(line.split() for line in (D / "radius/replay.log").read_text().splitlines())
    with ThreadPoolExecutor(4) as pool, (A / "packet.bin").open("wb") as out, (A / "packet.tsv").open("w") as log:
        for records in pool.map(day, jobs):
            for name, offset, index, raw in records:
                print(name, offset, index, out.tell(), len(raw), sep="\t", file=log)
                out.write(raw)
