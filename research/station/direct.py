"""Extract the Latvian station files separately with Python tarfile."""

import hashlib
import re
import tarfile
from pathlib import Path

D = Path("../titanskies-data")
A = D / "station-audit"
if __name__ == "__main__":
    for release, line in zip(("18", "21"), Path("research/source412/inputs.sha256").read_text().splitlines()[:2], strict=True):
        expected, name = line.split(maxsplit=1)
        with open(name, "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(name)
            stream.seek(0)
            seen = set()
            with tarfile.open(fileobj=stream, mode="r|gz") as archive:
                for m in archive:
                    if re.fullmatch(r"GHCNh_(LG[A-Z0-9-]+|MXU076122-1)_2026.psv", Path(m.name).name):
                        if m.name in seen or not m.isfile():
                            raise ValueError(m.name)
                        seen.add(m.name)
                        (A / (release + "_" + Path(m.name).name)).write_bytes(archive.extractfile(m).read())
            print(release, len(seen), flush=True)
