"""Build the portable replay archive. Only named local evidence is included."""

import csv
import hashlib
import zipfile
from pathlib import Path

A = Path("../titanskies-data/world-order")


def package():
    countries = {s[:2]: s[3:].strip() for s in (A.parent / "radius/countries.txt").read_text().splitlines() if s.strip()}
    countries["LS"] = "Liechtenstein"  # ISO LI in the station catalog
    with (A / "countries.csv").open() as source, (A / "country-results.csv").open("w") as out:
        rows = csv.DictReader(source)
        writer = csv.DictWriter(out, fieldnames=["name", *rows.fieldnames])
        writer.writeheader()
        for row in rows:
            row["name"] = countries[row["country"]]
            if sum(int(row[k]) for k in ("hits", "first_slot", "even_slot", "missing", "wrong_values")) != int(row["n"]):
                raise ValueError(row)
            if row["edition"].startswith("prefix-"):
                row["filter_hits"] = ""
            writer.writerow(row)
    files = {}
    for pattern in (
        "global-*.txt",
        "lean-*.csv",
        "flow-*.csv",
        "WorldWitness.lean",
        "rows.json",
        "kernel.log",
        "freeze",
        "groups.log",
        "world.log",
        "controls.csv",
        "outside.csv",
        "sensitivity.csv",
        "revision.csv",
        "countries.csv",
        "country-results.csv",
        "exceptions.csv",
        "neighbors.csv",
        "bulletins.csv",
        "tests.log",
    ):
        for p in A.glob(pattern):
            files["evidence/" + p.name] = p
    for pattern in (
        "research/station/world*",
        "research/station/census.py",
        "research_notes/source-412/decode/fast.c",
        "research_notes/source-412/decode/generate.py",
        "docs/research/source412/world*.md",
        "lean/WorldOrder.lean",
        "lean/StationAudit.lean",
        "lean/lean-toolchain",
        "tests/research/test_world_order.py",
    ):
        for p in Path().glob(pattern):
            files[str(p)] = p
    dest = A / "World-order.zip"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        lines = []
        for name, path in sorted(files.items()):
            data = path.read_bytes()
            archive.writestr(name, data)
            lines.append(hashlib.sha256(data).hexdigest() + "  " + name)
        archive.writestr("SHA256SUMS", "\n".join(lines) + "\n")
    with zipfile.ZipFile(dest) as archive:
        for line in archive.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ", 1)
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(name)
    print(len(lines), dest.stat().st_size)


if __name__ == "__main__":
    package()
