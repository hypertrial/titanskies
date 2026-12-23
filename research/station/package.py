"""Bundle reproducibility material locally. Omit bulk archives and global certificates."""

import hashlib
import zipfile
from pathlib import Path

A = Path("../titanskies-data/station-audit")
if __name__ == "__main__":
    files = {}
    for folder in ("research/station", "research/source412", "docs/research/source412"):
        for p in Path(folder).iterdir():
            if p.is_file():
                files[str(p)] = p
    for p in [
        Path("lean/lean-toolchain"),
        Path("lean/lakefile.lean"),
        *Path("lean").glob("Station*.lean"),
        Path("tests/research/test_station.py"),
    ]:
        files[str(p)] = p
    for pattern in (
        "freeze",
        "Witness.lean",
        "kernel.log",
        "packet.log",
        "packet.tsv",
        "fixture.log",
        "order.log",
        "order.csv",
        "parity.csv",
        "summary.csv",
        "agency.csv",
        "agency.parquet",
        "order.parquet",
        "history.csv",
        "agency.log",
        "certs.log",
        "replication.log",
        "validation.csv",
        "verified.log",
        "bounds.csv",
        "lean.log",
        "recheck.log",
        "18-*.csv",
        "21-*.csv",
        "lv-*.json",
    ):
        for p in A.glob(pattern):
            files["evidence/" + p.name] = p
    for name in ("meteo_stacijas.csv", "meteo_parametri.csv"):
        files["evidence/" + name] = A.parent / "rainfall-verification-v1/pilot-c" / name
    files["evidence/replay.log"] = A.parent / "radius/replay.log"
    path = A / "Station-evidence.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        records = []
        for name, p in sorted(files.items()):
            content = p.read_bytes()
            records.append(hashlib.sha256(content).hexdigest() + "  " + name)
            z.writestr(name, content)
        z.writestr("SHA256SUMS", "\n".join(records) + "\n")
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("zip integrity")
        for record in z.read("SHA256SUMS").decode().splitlines():
            digest, name = record.split("  ", 1)
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise ValueError(name)
    path.with_suffix(".zip.sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")
    print(len(files), path.stat().st_size)
