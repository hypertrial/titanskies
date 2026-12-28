"""Historical station census diagnostic over pinned retained archives."""

import hashlib
import json
import os
import re
import select
import subprocess
import time
from pathlib import Path

DAYS = ("20260502", "20260422", "20260417", "20260413", "20260409", "20260405", "20260327", "20260325", "20260320", "20260312", "20260218")


def _totals(raw, edition, expected):
    lines = raw.decode("ascii").splitlines()
    match = re.fullmatch(r"files (\d+) rows (\d+)", lines[0]) if lines else None
    fields = [line.split() for line in lines[1:]]
    if not match or len(fields) != 53 or any(len(x) != 2 or not x[1].isdigit() for x in fields) or len({x[0] for x in fields}) != 53:
        raise ValueError("invalid field census")
    total = sum(int(x[1]) for x in fields)
    if [edition, int(match[1]), int(match[2]), total] != expected or total != (18_794_401 if edition == "20260502" else 0):
        raise ValueError("census totals differ")
    return int(match[1]), int(match[2]), total


def census(data, evidence, output, edition, *, deadline):
    """Recount one retained edition; caller enforces aggregate resource limits."""
    root = Path(__file__).resolve().parents[3]
    data, evidence, output = map(Path, (data, evidence, output))
    if data != root / "titanskies-data" or evidence != root / "output/bettong-412-02" or edition not in DAYS:
        raise ValueError("unexpected roots or edition")
    parent = output.parent
    if (
        not output.is_absolute()
        or evidence not in output.parents
        or output.exists()
        or output.is_symlink()
        or parent.resolve(strict=True) != parent
        or not parent.is_dir()
        or parent.stat().st_uid != os.geteuid()
        or parent.stat().st_mode & 0o077
    ):
        raise ValueError("expected fresh output under private canonical parent")

    def left():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("historical census deadline")
        return remaining

    def sha(path):
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("noncanonical input")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while block := stream.read(1 << 20):
                left()
                digest.update(block)
        return digest.hexdigest()

    old = evidence / "onset03"
    inventory = old / "receipt.jsonl"
    pins = {
        inventory: "4703c6445155c6b88837653901ea0b88ac126ee5892e38a8116d3c7aa0dc3f55",
        old / "reconciled.json": "87b54dd421f64e168825ab0e905d65f43e214c00cb86e4e43c55499cb5c0a12f",
        old / "reader04": "5464d001eb6665525ec91de2b7cf9cacb75e3ccd41b8d2ad39b6094018ef2a66",
        old / "reader04.cpp": "805f8d83595e7cea06bfd673cba9377f85c94db89e8cce14431b35fc65d7a284",
        data / "onset412/current.xml": "326943b20ec4e56a9f0db5bf84938aa57a91f94e0c5c0b0437e94d41f636436e",
        Path("/usr/bin/bsdtar"): "ba9359d6adfec4f5271199a6148b5f526204ab867779bf356bc5ac241945fcb1",
    }
    # /usr/bin/bsdtar may resolve through an OS-provided alias; its bytes are pinned.
    tar = Path("/usr/bin/bsdtar").resolve(strict=True)
    pins[tar] = pins.pop(Path("/usr/bin/bsdtar"))

    def small(path, limit):
        with path.open("rb") as f:
            value = f.read(limit + 1)
        if len(value) > limit:
            raise ValueError("oversized reference")
        return value

    def base_check():
        for path, digest in pins.items():
            if sha(path) != digest:
                raise ValueError(f"reference drift: {path.name}")
        counts = {p.name: sha(p) for p in old.glob("2026*.counts04")}
        if (
            len(counts) != 11
            or hashlib.sha256(json.dumps(counts, sort_keys=True).encode()).hexdigest()
            != "432a70811f9124f9504ceefee6b1fdf574062907256f3ad826545374bb09f411"
        ):
            raise ValueError("counts inventory drift")
        return counts

    before = base_check()
    rows = [json.loads(line) for line in small(inventory, 65536).splitlines()]
    indexed = {}
    for row in rows:
        match = re.fullmatch(
            r"https://noaa-ghcnh-pds\.s3\.amazonaws\.com/hourly/archive/ghcn-hourly_v1\.1\.0_d2026_c(\d{8})\.tar\.gz", row["url"]
        )
        if not match or match[1] in indexed:
            raise ValueError("invalid historical inventory")
        indexed[match[1]] = row
    if set(indexed) != set(DAYS) or sum(r["size"] for r in rows) != 17653631361:
        raise ValueError("incomplete historical inventory")
    record = indexed[edition]
    archive = (evidence / record["path"]).resolve(strict=True)
    if root not in archive.parents or archive.stat().st_size != record["size"] or sha(archive) != record["sha256"]:
        raise ValueError("archive mismatch")
    reference = data / "onset412/0502.psv" if edition == "20260502" else old / "empty.psv"
    expected_hash = (
        "a7f6ba97160ae8f512949cbaa0831682969a8221c4b81d79c929d22597e11f42"
        if edition == "20260502"
        else "ed3de9875ef69b04eef6aee9401c5a5fcaf6d264ac8d99aea1138c8b76a6617e"
    )
    reference_size = reference.stat().st_size
    if (edition != "20260502" and reference_size != 69) or sha(reference) != expected_hash:
        raise ValueError("projection reference mismatch")
    expected_counts = small(old / (edition + ".counts04"), 65536)
    if hashlib.sha256(expected_counts).hexdigest() != before[edition + ".counts04"]:
        raise ValueError("unexpected edition counts")
    result = json.loads(small(old / "reconciled.json", 65536))
    expected = next(x for x in result["results"] if x[0] == edition)
    files, records, total = _totals(expected_counts, edition, expected)
    output.mkdir(mode=0o700)
    children = []
    env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin"}
    try:
        with archive.open("rb") as src, (output / "tar.log").open("xb") as err, (output / "counts").open("xb") as counts:
            tarproc = subprocess.Popen([str(tar), "-xOzf", "-"], stdin=src, stdout=subprocess.PIPE, stderr=err, env=env)
            children.append(tarproc)
            reader = subprocess.Popen([str(old / "reader04")], stdin=tarproc.stdout, stdout=subprocess.PIPE, stderr=counts, env=env)
            children.append(reader)
            tarproc.stdout.close()
            digest, length = hashlib.sha256(), 0
            while True:
                if not select.select([reader.stdout], [], [], left())[0]:
                    raise TimeoutError("historical reader stalled")
                block = os.read(reader.stdout.fileno(), 1 << 20)
                if not block:
                    break
                length += len(block)
                if length > reference_size:
                    raise ValueError("projection exceeds reference")
                digest.update(block)
            for child in children:
                if child.wait(timeout=left()) != 0:
                    raise ValueError("historical reader failed")
        if small(output / "tar.log", 0) or small(output / "counts", 65536) != expected_counts:
            raise ValueError("historical counts differ")
        if length != reference_size or digest.hexdigest() != expected_hash:
            raise ValueError("historical projection differs")
        if (
            base_check() != before
            or archive.stat().st_size != record["size"]
            or sha(archive) != record["sha256"]
            or sha(reference) != expected_hash
        ):
            raise ValueError("input changed")
        left()
        return dict(
            edition=edition,
            archive_sha256=record["sha256"],
            projection_sha256=expected_hash,
            counts_sha256=before[edition + ".counts04"],
            files=files,
            rows=records,
            source_412_field_occurrences=total,
            fields=53,
            qualified=False,
            diagnostic=True,
            scope="retained archive census; no independent acquisition or full edition qualification",
        )
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            if child.stdout is not None:
                child.stdout.close()
            child.wait()
