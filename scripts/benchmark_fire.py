#!/usr/bin/env python3
"""Offline hosted fire benchmark. All writes are to a disposable local store."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest.fire.budget import paused  # noqa: E402
from ingest.fire.discovery import ObjectInfo, hourly_prefix  # noqa: E402
from ingest.fire.download import scan_start_from_key  # noqa: E402
from ingest.fire.paged import load_publication, publish_publication, publish_scan  # noqa: E402
from ingest.fire.pipeline import audit_path  # noqa: E402
from ingest.fire.policies import FireContract, load_contract  # noqa: E402
from ingest.fire.publish import iso_utc  # noqa: E402
from ingest.fire.worker import run_hourly_ingest  # noqa: E402
from ingest.local_store import LocalFrameStore  # noqa: E402
from ingest.perf import ingest_run  # noqa: E402


def synthetic(folder: Path) -> list[Path]:
    from tests.python.fire import fixtures

    files = []
    for i in range(24):
        start = datetime(2026, 5, 25, 8, 1, 18, 300000, tzinfo=UTC) + timedelta(minutes=i * 5)
        fixtures.START, fixtures.END = start, start + timedelta(seconds=157)
        name = f"OR_ABI-L2-FDCC-M6_G19_s{start:%Y%j%H%M%S}3_e{fixtures.END:%Y%j%H%M%S}3_c{fixtures.END:%Y%j%H%M%S}9.nc"
        pixels = [fixtures.singleton_pixel(row=k // 10, col=k % 10) for k in range(100)]
        files.append(
            fixtures.write_synthetic_netcdf(
                folder / name, pixels, height=10, width=10, dataset_name=name, reported_override={"power": {"minimum": 0.0}}
            )
        )
    return files


def run(folder: Path, files: list[Path], warm: bool) -> dict[str, Any]:
    store = LocalFrameStore(folder / "data")
    contract = load_contract()
    objects = []
    for file in files:
        stamp = scan_start_from_key(file.name)
        if stamp is None:
            raise ValueError("expected standard FDCC names")
        key = hourly_prefix(stamp, contract) + file.name
        objects.append(ObjectInfo(key, file.stat().st_size, file.name, "", f"{contract.archive_base_url}/{key}"))
    first = scan_start_from_key(files[0].name)
    last = scan_start_from_key(files[-1].name)
    assert first and last
    now = last + timedelta(minutes=5)
    if warm:
        # Size a full timeline without pretending to have 576 independent samples.
        outcome = audit_path(files[0], source_url=objects[0].url, contract=contract, git_revision="benchmark")
        row = publish_scan(store, outcome, contract)
        rows = [{**row, "scanStart": iso_utc(first - timedelta(minutes=5 * n))} for n in range(1, 577)]
        publish_publication(store, rows, contract, now_iso=iso_utc(first), previous_path=None)
        store.put_json(
            "fire/v2/checkpoint.json",
            {"interpretationId": contract.policy.policy_id, "reconciledAt": iso_utc(first), "cleanedAt": iso_utc(first)},
            cache_seconds=60,
            overwrite=True,
        )
    requests = 0

    def listing(_policy: FireContract, prefix: str) -> list[ObjectInfo]:
        nonlocal requests
        requests += 1
        return [obj for obj in objects if obj.key.startswith(prefix)]

    def download(url: str, dest: Path, _policy: FireContract) -> tuple[Path, str]:
        nonlocal requests
        requests += 1
        shutil.copyfile(files[0].parent / Path(url).name, dest)
        return dest, ""

    (store.root / "fire/v2/pauses").mkdir(parents=True, exist_ok=True)
    with ingest_run(budget_seconds=300) as (metrics, _):
        result = run_hourly_ingest(
            store,
            contract,
            cache_dir=folder / "cache",
            git_revision="benchmark",
            now=now,
            lister=listing,
            downloader=download,
            stop_requested=lambda: paused(store),
        )
        snapshot = metrics.snapshot()
    if not result["ok"] or result["processed"] != len(files):
        raise RuntimeError(f"provide 24 consecutive scans ending near the hour boundary: {result}")
    manifest, path = load_publication(store, contract)
    assert manifest and path
    latest = manifest["scans"][0]
    head = len(store.get_bytes(path) or b"")
    overview = len(store.get_bytes(manifest["overviewPath"]) or b"")
    initial = (
        head + sum(len(store.get_bytes(p) or b"") for p in ("fire/v2/latest.json", "fire/v2/status.json", latest["summaryPath"])) + overview
    )
    return {
        "processed": result["processed"],
        "retained": len(manifest["scans"]),
        "headBytes": head,
        "overviewBytes": overview,
        "initialDataBytes": initial,
        "noaaRequests": requests,
        "noaaBytes": sum(f.stat().st_size for f in files),
        **{k: v for k, v in snapshot.items() if k.startswith("storage") or k in ("elapsedSeconds", "cpuSeconds")},
    }


def monthly(usage: dict[str, Any], visits: int) -> dict[str, float]:
    """USD before Pro credit, assuming available included edge requests and transfer."""
    runs = 31 * 24
    seconds = max(60, usage["elapsedSeconds"])
    cpu = max(10, usage["cpuSeconds"])
    advanced = max(100, usage["storageWrites"] + usage["storageLists"] + 10)
    initial = max(100000, usage["initialDataBytes"])
    # 20% read evidence; 10% each load a history page, points and geography.
    extras = 0.2 * 50_000 + 0.1 * 400_000 + 0.1 * 100_000 + 0.1 * 652_000
    # Include the 24 bounded legacy-summary reads in each run conservatively.
    migration_bytes = 24 * 5_000
    blob_gb = (visits * (initial + extras) + runs * max(1500000, usage["storageReadBytes"] + migration_bytes)) / 1e9
    costs = {
        "cpu": cpu * runs / 3600 * 0.128,
        "memory": seconds * 2 * runs / 3600 * 0.0106,
        "functionCalls": (runs + visits) * 0.60 / 1e6,
        "blobOperations": (advanced * runs * 5 + (visits * 7.5 + runs * (15 + 24)) * 0.40) / 1e6,
        "blobStorage": 1 * 0.023,
        "blobDelivery": blob_gb * 0.05,
        "originTransfer": blob_gb * 0.06,
        "deploymentReserve": 1.0,
    }
    return {k: round(v, 3) for k, v in {**costs, "total": sum(costs.values())}.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=Path, help="Use the last 24 consecutive cached NOAA scans in this directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        files = sorted(args.files.glob("OR_ABI-L2-FDCC-*.nc"))[-24:] if args.files else synthetic(folder)
        if len(files) != 24:
            parser.error("at least 24 files required")
        warm = run(folder / "warm", files[-12:], True)
        cold = run(folder / "cold", files, False)
        costs = {str(v): monthly(warm, v) for v in (10000, 50000)}
        print(json.dumps({"normal": warm, "recovery": cold, "monthlyEstimateUSD": costs}, indent=2))
        if (
            warm["retained"] != 576
            or warm["headBytes"] >= 25000
            or warm["overviewBytes"] >= 60000
            or warm["initialDataBytes"] >= 100000
            or warm["cpuSeconds"] > 10
            or warm["elapsedSeconds"] > 60
            or costs["10000"]["total"] > 2.5
            or costs["50000"]["total"] >= 5
        ):
            raise SystemExit("hosted fire benchmark exceeded target")


if __name__ == "__main__":
    main()
