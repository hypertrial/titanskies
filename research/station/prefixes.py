"""Scan only intact members of the retained incomplete releases."""

import csv
import hashlib
import io
import subprocess
import tarfile
from pathlib import Path

A = Path("../titanskies-data/station-audit")
H = Path("../titanskies-data/rainfall-verification-v1/history")


def scan(day, raw):
    with (A / f"prefix-{day}.psv").open("wb") as out, (A / f"prefix-{day}.log").open("wb") as err:
        with subprocess.Popen([A / "scan"], stdin=subprocess.PIPE, stdout=out, stderr=err) as proc:
            try:
                with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
                    for m in archive:
                        if m.isfile():
                            body = archive.extractfile(m).read()
                            if len(body) != m.size:
                                raise ValueError(day)
                            for row in csv.reader(io.StringIO(body.decode()), delimiter="|", strict=True):
                                if len(row) != 329:
                                    raise ValueError((day, m.name, len(row)))
                                if row[0] != "STATION":
                                    row[323] = ""
                                proc.stdin.write(("|".join(row) + "\n").encode())
            except tarfile.ReadError as e:
                if "unexpected end of data" not in str(e):
                    raise
            proc.stdin.close()
            if proc.wait():
                raise ValueError(day)


if __name__ == "__main__":
    with (H / "prefix/sample.csv").open() as stream:
        for row in csv.DictReader(stream):
            day = row["release"]
            raw = (H / f"prefix/{day}.slice").read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(day)
            if day in ("20260719", "20260720"):
                bigger = b"".join((H / f"july/{day}-{i:02}.slice").read_bytes() for i in range(20))
                if not bigger.startswith(raw):
                    raise ValueError(day)
                raw = bigger
            scan(day, raw)
