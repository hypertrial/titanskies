"""Re-read both original annual station archives without the previous projections."""

import gzip
import hashlib
import json
import sys
import tarfile
from collections import Counter
from pathlib import Path

RELEASES = {
    "18": (
        "observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz",
        "5d638bac51b4745fca1341edec0cad770ec8a0a3c05613a120d89780a6c464a6",
        202167985,
    ),
    "21": ("verified/ghcnh-20261221.tar.gz", "0fcb46473842fb359637d888bacf99c0f38416e9edf8e64a0dc03995769881b5", 203093335),
}
FIELDS = ("temperature", "wind_speed", "wind_direction", "station_level_pressure")


def columns(header):
    names = header.decode("ascii").rstrip("\r\n").split("|")
    if names[:3] != ["STATION", "Station_name", "DATE"]:
        raise ValueError("unexpected identity columns")
    offsets = []
    for field in FIELDS:
        i = names.index(field)
        if names[i : i + 6] != [
            field + s for s in ("", "_Measurement_Code", "_Quality_Code", "_Report_Type", "_Source_Code", "_Source_Station_ID")
        ]:
            raise ValueError("unexpected field layout")
        offsets.append(i)
    return offsets


def scan(archive, stream):
    counts = Counter()
    seen = set()
    for member in archive:
        if member.isdir():
            continue
        if not member.isfile() or not member.name.endswith(".psv") or member.name in seen:
            raise ValueError(member.name)
        seen.add(member.name)
        counts["files"] += 1
        with archive.extractfile(member) as f:
            indices = columns(f.readline())
            n = 0
            for n, line in enumerate(f, 1):
                if b"|2026-12-" not in line and b"|2026-11-" not in line:
                    continue
                if b"|412|" not in line:
                    continue
                cells = line.rstrip(b"\r\n").split(b"|", max(indices) + 6)
                if not cells[2].startswith((b"2026-11-", b"2026-12-")):
                    continue
                if not any(cells[i + 4] == b"412" for i in indices):
                    continue
                if member.name.split("/")[-1] != "GHCNh_" + cells[0].decode() + "_2026.psv":
                    raise ValueError("wrong station")
                record = [str(counts["files"]), str(n), cells[0].decode(), cells[2].decode()]
                for i in indices:
                    record.extend(v.decode() for v in cells[i : i + 6])
                stream.write("|".join(record) + "\n")
                counts["selected"] += 1
            counts["rows"] += n
        if counts["files"] % 1000 == 0:
            print(counts, flush=True)
    return counts


def run(root, out, edition):
    name, digest, total = RELEASES[edition]
    src = root / name
    with src.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("wrong archive")
    dest = out / (edition + ".psv")
    with dest.open("x") as stream, gzip.open(src, "rb") as gz, tarfile.open(fileobj=gz, mode="r|", bufsize=2**20) as archive:
        counts = scan(archive, stream)
    if counts["rows"] != total or counts["files"] != 12581:
        raise ValueError(counts)
    with dest.open("rb") as f:
        counts["output_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    counts["archive_sha256"] = digest
    with dest.with_suffix(".json").open("x") as f:
        json.dump(counts, f, sort_keys=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
