from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingest.fire.backfill import backfill_range, summarize_rows
from ingest.fire.discovery import ObjectInfo
from ingest.fire.policies import load_contract
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

START = datetime(2026, 5, 25, 9, 0, tzinfo=UTC)
END = datetime(2026, 5, 25, 10, 0, tzinfo=UTC)


def _objects_and_fakes(tmp_path: Path) -> tuple[Any, Any]:
    contract = load_contract()
    good = write_synthetic_netcdf(tmp_path / "good.nc", [singleton_pixel()])
    bad = write_synthetic_netcdf(
        tmp_path / "bad.nc", [singleton_pixel(row=1, col=1)], reported_override={"temperature": {"minimum": 0.0}, "power": {"minimum": 0.0}}
    )
    objects = []
    sources = {}
    for name, source in (("a.nc", good), ("b.nc", bad)):
        key = f"ABI-L2-FDCC/2026/145/09/{name}"
        objects.append(
            ObjectInfo(key=key, size=source.stat().st_size, etag='"x"', last_modified="", url=f"{contract.archive_base_url}/{key}")
        )
        sources[key] = source

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        return [obj for obj in objects if obj.key.startswith(prefix)]

    def downloader(url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        key = next(item for item in objects if item.url == url).key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(sources[key], dest)
        return dest, "0" * 64

    return lister, downloader


def test_backfill_summary_and_resume(tmp_path: Path) -> None:
    contract = load_contract()
    lister, downloader = _objects_and_fakes(tmp_path)
    resume = tmp_path / "backfill.jsonl"
    first = backfill_range(
        contract,
        start=START,
        end=END,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        max_scans=1,
        resume_path=resume,
        lister=lister,
        downloader=downloader,
    )
    assert first["discovered"] == 2
    assert first["summary"]["scansExamined"] == 1
    second = backfill_range(
        contract,
        start=START,
        end=END,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        resume_path=resume,
        lister=lister,
        downloader=downloader,
    )
    assert second["summary"]["scansExamined"] == 2
    rows = second["rows"]
    assert {row["key"].rsplit("/", 1)[-1] for row in rows} == {"a.nc", "b.nc"}
    summary = summarize_rows(rows)
    # Temperature zero lies outside its declared range, power zero is a valid number.
    assert summary["temperature"]["positiveDecodedMinima"] == 2
    assert summary["temperature"]["reportedZeroMinimum"] == 0
    assert summary["temperature"]["missingMinimum"] == 1
    assert summary["power"]["positiveDecodedMinima"] == 2
    assert summary["power"]["reportedZeroMinimum"] == 1
    assert summary["power"]["missingMinimum"] == 0
    bad = next(row for row in rows if row["key"].endswith("b.nc"))
    assert bad["quantities"]["temperature"]["reportedMinimumMissing"] is True
    assert bad["quantities"]["temperature"]["reportedMinimumRaw"] == "0.0"
    assert bad["quantities"]["temperature"]["reportedMinimumZero"] is False
    assert bad["quantities"]["power"]["reportedMinimumZero"] is True
    assert summary["area"]["positiveDecodedMinima"] == 2
    assert second["historicalReference"]["scansExamined"] == 2016
    assert resume.is_file()


def test_backfill_reaudits_resume_rows_from_previous_interpretation(tmp_path: Path) -> None:
    contract = load_contract()
    lister, downloader = _objects_and_fakes(tmp_path)
    resume = tmp_path / "backfill.jsonl"
    legacy_key = "ABI-L2-FDCC/2026/145/09/a.nc"
    resume.write_text(json.dumps({"key": legacy_key, "quantities": {}, "verification": {"temperature": "UNSAT"}}) + "\n")
    result = backfill_range(
        contract,
        start=START,
        end=END,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        max_scans=1,
        resume_path=resume,
        lister=lister,
        downloader=downloader,
    )
    row = result["rows"][0]
    assert row["key"] == legacy_key
    assert row["interpretationId"] == contract.policy.policy_id
    assert row["quantities"]["temperature"]["reportedMinimumMissing"] is False
    assert row["verification"]["temperature"] == "SAT"
    assert len(resume.read_text().splitlines()) == 2
