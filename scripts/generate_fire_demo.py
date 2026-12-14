#!/usr/bin/env python3
"""Generate the offline fire/v1 demo publication under public/demo/fire.

Builds three synthetic scans (compatible multi-pixel, singleton contradiction,
empty), audits them end-to-end, and publishes them with the real publisher so
the demo exercises exactly the production publication path.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "python" / "fire"))

import fixtures  # noqa: E402

from ingest.fire.pipeline import audit_path  # noqa: E402
from ingest.fire.policies import load_contract  # noqa: E402
from ingest.fire.publish import build_manifest, iso_utc, publish_manifest, publish_scan_assets, write_fire_status  # noqa: E402
from ingest.local_store import LocalFrameStore  # noqa: E402


def _scan_times(hour: int, minute: int) -> tuple[datetime, datetime]:
    start = datetime(2026, 5, 25, hour, minute, 18, 300000, tzinfo=UTC)
    return start, start + timedelta(seconds=157, microseconds=300000)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate offline fire demo publication")
    parser.add_argument("--output", default=str(ROOT / "public" / "demo"))
    args = parser.parse_args(argv)

    contract = load_contract()
    store = LocalFrameStore(Path(args.output), url_prefix="/demo")
    entries: list[dict[str, Any]] = []

    scenarios = [
        (
            _scan_times(9, 31),
            [
                fixtures.singleton_pixel(row=1, col=2, temp_raw=1000, area_raw=10, power=10.0),
                fixtures.singleton_pixel(row=2, col=3, temp_raw=3000, area_raw=30, power=30.0),
            ],
            None,
        ),
        (
            _scan_times(9, 36),
            [fixtures.singleton_pixel()],
            {"temperature": {"minimum": 0.0}, "area": {"minimum": 0.0}, "power": {"minimum": 0.0}},
        ),
        (_scan_times(9, 41), [], None),
    ]
    with tempfile.TemporaryDirectory(prefix="titanskies-fire-demo-") as tmp:
        for index, ((start, end), pixels, override) in enumerate(scenarios):
            fixtures.START = start
            fixtures.END = end
            name = f"demo-scan-{index}.nc"
            path = fixtures.write_synthetic_netcdf(Path(tmp) / name, pixels, reported_override=override)
            source_url = f"https://noaa-goes19.s3.amazonaws.com/ABI-L2-FDCC/2026/145/09/{name}"
            outcome = audit_path(path, source_url=source_url, contract=contract, git_revision="demo")
            entries.append(publish_scan_assets(store, outcome, contract))

    # Fixed timestamp: demo output must be byte-identical across runs so
    # scripts/verify-demo can gate on git cleanliness.
    now = datetime(2026, 5, 25, 9, 41, 18, 300000, tzinfo=UTC)
    manifest = build_manifest(entries, contract, generated_at=iso_utc(now))
    pointer = publish_manifest(store, manifest, contract, now_iso=iso_utc(now))
    contradictions = sum(len(entry.get("contradictions") or []) for entry in manifest["scans"])
    write_fire_status(
        store,
        contract,
        {
            "version": 1,
            "updatedAt": iso_utc(now),
            "outcome": "ok",
            "error": None,
            "freshness": {
                "latestScanStart": manifest["scans"][0].get("scanStart") if manifest["scans"] else None,
                "staleAfterMinutes": contract.stale_after_minutes,
                "isStale": False,
            },
            "ingestion": {"lastRunAt": iso_utc(now), "discovered": len(entries), "processed": len(entries), "failed": 0, "skipped": 0},
            "verification": {"scansAnalysed": len(entries), "contradictions": contradictions, "latestByQuantity": {}},
        },
    )
    # Prune orphan manifests from previous generations.
    manifests_dir = Path(args.output) / "fire" / "manifests"
    current_manifest = Path(pointer["manifestPath"]).name
    for stale in manifests_dir.glob("*.json"):
        if stale.name != current_manifest:
            stale.unlink()
    print(f"fire demo published: {pointer['manifestPath']} scans={len(entries)} contradictions={contradictions}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
