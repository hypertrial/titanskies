"""Seal a local evidence bundle. All fetched records stay outside the repository."""

import hashlib
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

T = Path("../titanskies-data/trace412")


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    if shutil.disk_usage(T).free < 512 * 2**20:
        raise RuntimeError("low space")
    files = sorted(
        p
        for p in T.rglob("*")
        if p.is_file() and not p.is_symlink() and p.name != "SHA256SUMS" and not p.name.endswith(".tmp") and "__pycache__" not in p.parts
    )
    if any(
        not (T / name).is_file()
        for name in (
            "TraceWitness.lean",
            "trace.csv",
            "ebum.bin",
            "original.psv",
            "above-18.txt",
            "above-21.txt",
            "permutations.txt",
            "panel.csv",
            "totals-partial.csv",
            "kernel.log",
        )
    ):
        raise ValueError("incomplete replay")
    sums = "".join(f"{digest(p)}  {p.relative_to(T)}\n" for p in files)
    manifest = T / "SHA256SUMS"
    manifest.write_text(sums)
    sources = sorted(
        [
            *Path("research/station").glob("trace_*.*"),
            *Path("docs/research/source412").glob("*.md"),
            *Path("lean").glob("*.lean"),
            Path("lean/lean-toolchain"),
            Path("tests/research/test_trace412.py"),
            Path("research/source412/census.c"),
            Path("research/source412/inputs.sha256"),
            Path("research_notes/source-412/decode/fast.c"),
            Path("research_notes/source-412/decode/generate.py"),
            Path("research/station/prefixes.py"),
            Path("research/station/corroborate.py"),
            Path("research/station/order.py"),
            Path("pyproject.toml"),
            Path("uv.lock"),
        ]
    )
    version = hashlib.sha256((sums + "".join(digest(p) for p in sources)).encode()).hexdigest()[:16]
    dest = T.parent / f"Source412-{version}.zip"
    with TemporaryDirectory(dir=T.parent) as tmp:
        archive = dest if dest.exists() else Path(tmp) / dest.name
        if archive != dest:
            with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
                for p in [manifest, *files]:
                    z.write(p, "titanskies-data/trace412/" + str(p.relative_to(T)))
                for p in sources:
                    z.write(p, "titanskies/" + str(p))
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None or z.read("titanskies-data/trace412/SHA256SUMS") != sums.encode():
                raise ValueError(archive)
            for p in sources:
                if z.read("titanskies/" + str(p)) != p.read_bytes():
                    raise ValueError(p)
            for line in sums.splitlines():
                h, n = line.split("  ", 1)
                if hashlib.sha256(z.read("titanskies-data/trace412/" + n)).hexdigest() != h:
                    raise ValueError(n)
        if archive != dest:
            dest.hardlink_to(archive)
    dest.with_suffix(".zip.sha256").write_text(f"{digest(dest)}  {dest.name}\n")
    print(dest, len(files), len(sources), dest.stat().st_size)


if __name__ == "__main__":
    main()
