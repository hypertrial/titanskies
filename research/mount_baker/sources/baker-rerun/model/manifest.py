from pathlib import Path
import os, hashlib

os.chdir("..")
files = []
for f in sorted(Path(".").rglob("*")):
    if not f.is_file() or f.name.startswith(".") or set(f.parts) & {"__pycache__", "env", "mamba", "bin"}:
        continue
    if f.parts[0] == "model":
        if len(f.parts) > 2 and f.parts[1] not in ("cycles", "paths", "gauges", "stages", "chunks"):
            continue
        if len(f.parts) == 2 and not (
            f.suffix in [".py", ".csv", ".tsv", ".sh", ".f90", ".F90", ".md"]
            or f.name.startswith("objects")
            or f.name in ["checks.log", "src.tgz", "routelink.txt", "geometry.nc", "version.txt"]
        ):
            continue
    if f.name == "SHA256SUMS":
        continue
    files.append(f)
with open("SHA256SUMS", "w") as f:
    for p in files:
        with p.open("rb") as src:
            f.write(hashlib.file_digest(src, "sha256").hexdigest() + "  " + str(p) + "\n")
print(len(files))
