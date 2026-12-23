"""List all retained paths and verify core inputs without duplicating raw files."""

import csv
import hashlib
import os
from collections import Counter
from pathlib import Path

data = Path("../titanskies-data")
out = data / "trace412"
out.mkdir(exist_ok=True)
counts = Counter()
sizes = Counter()
with (out / "files.csv.tmp").open("w") as stream:
    writer = csv.writer(stream)
    writer.writerow(["path", "size", "mtime_ns", "kind"])

    def fail(err):
        raise err

    for root, dirs, files in os.walk(data, onerror=fail):
        dirs.sort()
        if Path(root) == data:
            dirs.remove("trace412")
        for name in sorted(files):
            p = Path(root) / name
            k = p.relative_to(data)
            st = p.lstat()
            counts[k.parts[0]] += 1
            sizes[k.parts[0]] += st.st_size
            writer.writerow([k, st.st_size, st.st_mtime_ns, "link" if p.is_symlink() else "file"])
(out / "files.csv.tmp").replace(out / "files.csv")
with (out / "collections.csv").open("w") as stream:
    writer = csv.writer(stream)
    writer.writerow(["collection", "files", "logical_bytes"])
    for k in sorted(counts):
        writer.writerow([k, counts[k], sizes[k]])
print(sum(counts.values()), sum(sizes.values()), flush=True)
with (out / "inputs.tmp").open("w") as stream:
    for line in Path("research/source412/inputs.sha256").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        with open(name, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(name)
        print(line, file=stream)
(out / "inputs.tmp").replace(out / "inputs.sha256")
