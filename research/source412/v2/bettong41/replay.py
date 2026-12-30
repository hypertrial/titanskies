"""Replay the reviewed derived evidence. Run in isolated Python with the original ZIP."""

import atexit
import hashlib
import json
import platform
import runpy
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import zipfile
from importlib import metadata, util
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = "172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94"
WHEEL = "84f4bdfdb7e68dbb54b7435fe87d8dee71fbef0b0c3fca7e727f597ccc7b2fd6"
PAYLOAD = "179c86d69944e80abb2215d8e491ae29a5ff5dae220ff5738c59f90f9c6bef91"
PROOF = "1c58b07ce09aadc1ce3809353636dd2ad1cd630fec2f86f3820e86a429e32c6f"


def sha(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular file {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def runtime():
    if (
        not sys.flags.isolated
        or not sys.dont_write_bytecode
        or sys.flags.optimize
        or sys.version_info[:2] != (3, 12)
    ):
        raise ValueError("Use Python 3.12 with -IB and assertions enabled")
    if (sys.platform, platform.machine()) != ("darwin", "arm64"):
        raise ValueError("The reviewed Bettong wheel requires Apple Silicon and macOS 27")
    lock = tomllib.loads((HERE / "uv.lock").read_text())
    packages = {p["name"]: p for p in lock["package"] if "registry" in p["source"]}
    if packages["bettong"]["version"] != "4.1.0" or [
        w["hash"] for w in packages["bettong"]["wheels"]
    ] != ["sha256:" + WHEEL]:
        raise ValueError("Wrong Bettong wheel pin")
    for name, package in packages.items():
        if metadata.version(name) != package["version"]:
            raise ValueError(f"Wrong installed version of {name}")
    # -B disables writing, but Python can still read stale bytecode. Keep every
    # later import, including lazy imports by the private check, on a fresh path.
    if "bettong" in sys.modules:
        raise ValueError("Start a fresh process before loading Bettong")
    cache = tempfile.TemporaryDirectory()
    atexit.register(cache.cleanup)
    sys.pycache_prefix = cache.name
    root = Path(sysconfig.get_path("purelib")).resolve() / "bettong"
    spec = util.find_spec("bettong")
    if root.is_symlink() or not spec or spec.origin != str(root / "__init__.py"):
        raise ValueError("Expected installed Bettong")
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if "__pycache__" in path.relative_to(root).parts:
            continue
        if path.is_symlink():
            raise ValueError("Linked package member")
        if not path.is_dir():
            digest.update(path.relative_to(root.parent).as_posix().encode() + b"\0")
            digest.update(bytes.fromhex(sha(path)))
    if digest.hexdigest() != PAYLOAD:
        raise ValueError("Installed Bettong files differ from the approved release")
    from bettong.canonical import digest_of
    from bettong.engine import installed_engine, installed_proof

    if digest_of(installed_proof(installed_engine())) != PROOF:
        raise ValueError("Bettong proof receipt differs")


def replay(archive):
    runtime()
    binding = json.loads((HERE / "claims.json").read_bytes())
    for name in ("science.py", "uv.lock", "pyproject.toml", "replay.py"):
        if sha(HERE / name) != binding["files"][name]:
            raise ValueError(f"Unverified replay input: {name}")
    if sha(archive) != ARCHIVE or binding["evidence_sha256"] != ARCHIVE:
        raise ValueError("Expected the original Source 412 evidence archive")
    with tempfile.TemporaryDirectory() as work:
        # Only the exact reviewed archive may supply executable component checks.
        with archive.open("rb") as source:
            data = source.read()
        if hashlib.sha256(data).hexdigest() != ARCHIVE:
            raise ValueError("Archive changed before extraction")
        import io

        with zipfile.ZipFile(io.BytesIO(data)) as package:
            package.extractall(work)
        root = Path(work) / "Source412-v1"
        subprocess.run([sys.executable, "-IB", "verify.py"], cwd=root, check=True)
        got = runpy.run_path(str(HERE / "science.py"))["audit"](root)
        if json.dumps(got, sort_keys=True, allow_nan=False) != json.dumps(
            binding["derived"], sort_keys=True, allow_nan=False
        ):
            raise ValueError("Derived claims differ from this edition")
        osaka = root / "osaka"
        subprocess.run([sys.executable, "-IB", "resample.py"], cwd=osaka, check=True)
        subprocess.run(
            ["lean", "+leanprover/lean4:v4.35.0", "OsakaChecks.lean"], cwd=osaka, check=True
        )
    print("PASS Bettong 4.1.0 derived replay, resampling and Osaka Lean arithmetic")
    print("Private reconstruction and acquisition are outside this replay.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -IB replay.py /path/to/Source412-evidence-v1.zip")
    replay(Path(sys.argv[1]))
