"""Bounded local diagnostics over retained Source 412 paper evidence.

This is not a complete raw-input investigation or a qualification result.
"""

import contextlib
import csv
import gzip
import hashlib
import io
import json
import os
import signal
import time
from pathlib import Path

from research.source412.study import _regular

ROOT = Path(__file__).resolve().parents[3]
ADAPTERS = ROOT / "titanskies/research/source412"
PAPER = ROOT / "publications/papers/source412/evidence/Source412-v1"
WORK = ROOT / "output/bettong-412-01"
PRIVATE = ROOT / "output/bettong-412-02"
ORDER_SHA256 = "8d5a3a9c4aa84eaacc5f5f1632ad66534b01c5f39377dbcaebb1601d6b387de4"
# Local December 18 baseline, including unselected rows. Acquisition is a separate question.
EXTRACTS_SHA256 = "fd441ec71112caa35e8cef4565378de556f83c621d3bc2e6efa028cabab4bcae"


def _digest(path):
    with _regular(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _json(path):
    with _regular(path) as stream:
        data = stream.read(1_000_001)
    if len(data) > 1_000_000:
        raise ValueError(f"reference too large: {path}")
    return json.loads(data)


def _extracts(directory):
    """Freeze the retained Latvia extracts separately from the national retrieval ledger."""
    paths = [directory / "order18.txt", directory / "packet.csv"]
    with gzip.open(PAPER / "attribution/tables/latvia-flags.csv.gz", "rt", newline="") as stream:
        stations = {row["station"] for row in csv.DictReader(stream)}
    if len(stations) != 12 or not all(len(s) == 5 and s.isascii() and s.isdigit() for s in stations):
        raise ValueError("unexpected Latvia station identifiers")
    paths.extend(directory / f"18_GHCNh_LGM000{sid}_2026.psv" for sid in sorted(stations))
    for pattern, expected in (("*.ncep", 266), ("18-*.parquet", 10)):
        files = sorted(directory.glob(pattern))
        if len(files) != expected:
            raise ValueError(f"unexpected Latvia extract count for {pattern}")
        paths.extend(files)
    inventory = {path.name: _digest(path) for path in paths}
    raw = json.dumps(inventory, sort_keys=True).encode("ascii")
    if hashlib.sha256(raw).hexdigest() != EXTRACTS_SHA256:
        raise ValueError("unexpected Latvia extract inventory")
    return raw


def _private_dir(path):
    st = path.lstat()
    if path.resolve(strict=True) != path or not path.is_dir() or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise ValueError(f"not a canonical private directory: {path}")


def run(data, evidence, output, order, *, deadline):
    """Run three retained-evidence adapters; deadline is monotonic seconds.

    Create a fresh path under a private evidence directory.
    Any files left on failure are partial evidence only.
    Caller must enforce aggregate resources and retain failed attempts.
    """
    data, evidence, output, order = map(Path, (data, evidence, output, order))
    if data != ROOT / "titanskies-data" or evidence != PRIVATE:
        raise ValueError("unexpected data or evidence root")
    if not output.is_absolute() or not order.is_absolute() or PRIVATE not in output.parents:
        raise ValueError("unexpected output or order path")
    _private_dir(PRIVATE)
    _private_dir(output.parent)
    if output.exists() or output.is_symlink() or order.resolve(strict=True) != order or not order.is_file():
        raise ValueError("output must not exist and order must be a canonical file")
    if order.stat().st_size != 22_186_838 or _digest(order) != ORDER_SHA256:
        raise ValueError("invalid December 18 order")
    if not isinstance(deadline, (int, float)) or not 0 < deadline - time.monotonic() < float("inf"):
        raise ValueError("invalid or expired deadline")
    if signal.getitimer(signal.ITIMER_REAL)[0]:
        raise ValueError("an existing deadline timer is active")

    pins = {
        ADAPTERS / "bettong_latvia.py": "ef1ed30d43ead76ec924b84ceb598d2eac41dce33da48fe63127b5bad248ede7",
        ADAPTERS / "bettong_inventory.py": "9a20be40761f7a58fcda92fb19300acce9b63b0a8f56b06a7598a8a27973d625",
        ADAPTERS / "bettong_daily.py": "03cde59c2d2d36af607b8d767fb9340d6281836662a136e12a914967880aa49f",
        ADAPTERS / "bettong_osaka.py": "2d3312a626bd0805bc5cab60115f26a1b3219f23d1e2faac74d4ddc578232451",
        PRIVATE / "latvia07.json": "93e98c443a23a68a342f60ca814faea9c616e0dcd6b3b67b495d1b8424a500ae",
        PRIVATE / "daily03.json": "e36ce852929396eb90f0c4e49e6cb16754bd4cc8da8b809d9bca1510610b4e2c",
        PRIVATE / "osaka03.json": "5b6c57229f036ef40a2af26419979e4c2336840041bc308177990aa73c2755b5",
        PAPER / "retrieval.csv": "55f57793c84dd88876c66e212f43ca552ede76f79a0f045216119996c284a330",
        PAPER / "attribution/tables/latvia-flags.csv.gz": "3de6408b3d5b0a5a0e381d5e424e671d22c9bac5bc82088e5af5595c6307af8e",
        PAPER / "attribution/tables/agency.csv": "6c601277f43723353b00823941e5e1d83e0e1604b2eb3d902a5c0a81dafb9e4d",
        PAPER / "attribution/tables/daily.csv": "5c9720316c05157201a5bc2b43e8832bda79147609c7f4ef0fc0e4b78db38030",
        PAPER / "attribution/tables/hourly-changes.csv.gz": "2ccdf73b0e1ef55375a31e84a81fa0b47458b18a7f2e6d369da06cd1cf27ef27",
        PAPER / "osaka/SHA256SUMS": "91eb39be01979dc7a8511ef4a2061201c42b8a499d04aa6a5998b25a14ac29b2",
        PAPER / "osaka/daily.csv": "d6d978ad2154d77000846648ef4b74753084e9408f68116bde57e1b01663a46e",
        PAPER / "osaka/contributions.csv": "d34ebe8e725f011ae4438b540afe6fbf9503d73dd0a8a6d09ca29a37377c47e3",
        PAPER / "osaka/positions.csv": "2fbca111c15bc58ac9f9b3cb5675aba605373b108fd9967b4f8b3eb038c9d1ae",
        data / "rainfall-verification-v1/pilot-c/meteo_stacijas.csv": "e420297f54a572d6cae94ab5c7cc78b708ec731a0c4e83bd0ab57ea0bc8b8d52",
        WORK / "selected.jsonl": "1ee90efb6f49d5c4479fe6980c2f3d6091d2d8ea9839ce2cd820973fdcb6e242",
        WORK / "days.parquet": "53f9df6aef5dc8cc637db6798f48a212f9f4ea61b21d063e9b3e14a9b16d24bf",
        WORK / "reference.parquet": "94b75db57c140d3b2146f9a48848dd0c993f26cc627b63c14d303bbff706ee49",
    }

    manifest = PAPER / "osaka/SHA256SUMS"
    if _digest(manifest) != pins[manifest]:
        raise ValueError("Osaka manifest digest mismatch")
    with _regular(manifest) as stream:
        manifest_bytes = stream.read(1_000_001)
    if len(manifest_bytes) > 1_000_000:
        raise ValueError("Osaka manifest too large")
    names = set()
    for line in manifest_bytes.decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if Path(name).name != name or name in names or len(digest) != 64:
            raise ValueError("invalid Osaka manifest entry")
        names.add(name)
        path = PAPER / "osaka" / name
        if path in pins and pins[path] != digest:
            raise ValueError("Osaka pin mismatch")
        pins[path] = digest

    def verify():
        for path, digest in pins.items():
            if _digest(path) != digest:
                raise ValueError(f"input digest mismatch: {path}")

    def expired(_signum, _frame):
        raise TimeoutError("paper diagnostic deadline exceeded")

    output.mkdir(mode=0o700)
    _private_dir(output)
    old_handler = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, max(0.000001, deadline - time.monotonic()))
        verify()
        from research.source412 import bettong_daily, bettong_latvia, bettong_osaka

        extracts = _extracts(data / "station-audit")
        with (output / "extracts.json").open("xb") as sink:
            sink.write(extracts)
        with contextlib.redirect_stdout(io.StringIO()):
            bettong_latvia.main(output / "latvia.json")
            daily_result = bettong_daily.audit(WORK, PAPER / "attribution/tables", order, ORDER_SHA256)
        with contextlib.redirect_stdout(io.StringIO()) as capture:
            bettong_osaka.main()
        osaka_result = json.loads(capture.getvalue())
        actual, expected = _json(output / "latvia.json"), _json(PRIVATE / "latvia07.json")
        for result in (actual, expected):
            del result["elapsed_seconds"], result["self_peak_rss_bytes"]
        if actual != expected or len(actual["national_snapshot_sha256_observed"]) != 39:
            raise ValueError("Latvia reference mismatch")
        if daily_result != _json(PRIVATE / "daily03.json") or osaka_result != _json(PRIVATE / "osaka03.json"):
            raise ValueError("paper reference mismatch")
        verify()
        if (
            _extracts(data / "station-audit") != extracts
            or _digest(output / "extracts.json") != EXTRACTS_SHA256
            or _digest(order) != ORDER_SHA256
        ):
            raise ValueError("paper inputs changed during study")
        for name, result in (("daily.json", daily_result), ("osaka.json", osaka_result)):
            with (output / name).open("x", encoding="utf-8") as sink:
                json.dump(result, sink, sort_keys=True, indent=2)
                sink.write("\n")
        if time.monotonic() >= deadline:
            raise TimeoutError("paper diagnostic deadline exceeded")
        return {
            "scope": "retained-evidence Latvia reconciliation and conditional daily and Osaka derived-table checks",
            "diagnostic": True,
            "qualified": False,
            "limitations": [
                "Derived projections and retained extracts are not independent raw acquisition or complete selection.",
                "This stage does not establish a complete paper investigation or production assurance.",
            ],
            "result_sha256": {name: _digest(output / name) for name in ("extracts.json", "latvia.json", "daily.json", "osaka.json")},
        }
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)
