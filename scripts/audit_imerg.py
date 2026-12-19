"""Real-data audit for the IMERG daily and monthly claims over GES DISC files.

Sampled days (2025, the months with IMERG Final v07 data in CMR) are pulled
from GES DISC with the operator's Earthdata token (``EARTHDATA_TOKEN`` from
the environment or the repo ``.env``; never printed): 48 half-hourly and 1
daily granule per day for the daily exact-accumulation claim, and 30 daily
plus 1 monthly granule for the monthly calibration-interval claim.

The promoted checker decides every cell, so the full 1800x3600 grid is
audited on a fixed spatial stride (every 15th row and column) and the summary
states the stride and sampled-cell count. Grids are read with the promoted
reader, so missing/nonfinite/negative handling matches the public claims:
missing cells are unavailable, never zero-filled.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CMR_GRANULES = "https://cmr.earthdata.nasa.gov/search/granules.json"
CMR_COLLECTIONS = "https://cmr.earthdata.nasa.gov/search/collections.json"
COLLECTIONS = {"hhr": "GPM_3IMERGHH", "df": "GPM_3IMERGDF", "mo": "GPM_3IMERGM"}
DAILY_DAYS = ["2025-02-15", "2025-04-15", "2025-06-15", "2025-07-15", "2025-08-15", "2025-09-15"]
MONTHLY_MONTH = "2025-09"
STRIDE = 15


def load_token() -> str:
    token = os.environ.get("EARTHDATA_TOKEN", "")
    if not token:
        env_path = ROOT / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith("EARTHDATA_TOKEN="):
                    token = line.split("=", 1)[1].strip().strip('"').strip("'")
    return token


def get_json(url: str) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                return json.load(response)
        except Exception as error:
            last = error
            time.sleep(5 * (attempt + 1) ** 2)
    raise RuntimeError(f"CMR request failed after retries: {last}")


def collection_concept(short_name: str) -> str:
    data = get_json(f"{CMR_COLLECTIONS}?short_name={short_name}&page_size=5")
    for entry in data["feed"]["entry"]:
        if entry.get("short_name") == short_name:
            return str(entry["id"])
    raise RuntimeError(f"no CMR collection for {short_name}")


def download(url: str, token: str, dest: Path) -> None:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
            tmp = dest.with_suffix(dest.suffix + ".part")
            with urllib.request.urlopen(request, timeout=900) as response, tmp.open("wb") as out:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
            tmp.replace(dest)
            return
        except Exception as error:  # GES DISC intermittently returns 502s
            last_error = error
            time.sleep(5 * (attempt + 1) ** 2)
    raise RuntimeError(f"download failed after retries: {last_error}")


def granule_files(cache: Path, kind: str, concept: str, day: str, token: str) -> list[Path]:
    # Cache first: CMR granule queries are slow, and a rerun after a fix
    # should reuse whatever a previous run already downloaded. Granule
    # titles embed the YYYYMMDD start, so a filename glob finds the day.
    kind_dir = cache / kind
    if kind_dir.is_dir():
        ymd = day.replace("-", "")
        cached = sorted(p for p in kind_dir.glob(f"*{ymd}*") if not p.name.endswith(".part"))
        if cached:
            return cached
    data = get_json(f"{CMR_GRANULES}?collection_concept_id={concept}&temporal={day}T00:00:00Z,{day}T23:59:59Z&page_size=100")
    entries = data["feed"]["entry"]
    paths: list[Path] = []
    for entry in entries:
        url = next(link["href"] for link in entry["links"] if "data" in link.get("rel", ""))
        dest = cache / kind / (str(entry["title"]).replace(":", "_") + ".nc4")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            print(f"downloading {dest.name}", flush=True)
            download(url, token, dest)
        paths.append(dest)
    return paths


def sliced_flat(field: Any) -> tuple[Fraction | None, ...]:
    # The reader already applied STRIDE when the field was read.
    return field.flat_values()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "imerg-audit")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    from ingest.imerg.checker import check_daily_grid, check_monthly
    from ingest.imerg.reader import read_precipitation_cal

    token = load_token()
    if not token:
        print("EARTHDATA_TOKEN missing (env or repo .env)", file=sys.stderr)
        return 2
    concepts = {kind: collection_concept(name) for kind, name in COLLECTIONS.items()}
    print(f"collections: {concepts}", flush=True)

    daily_summary: dict[str, Any] = {}
    for day in DAILY_DAYS:
        try:
            hhr_paths = granule_files(args.cache_dir, "hhr", concepts["hhr"], day, token)
            df_paths = granule_files(args.cache_dir, "df", concepts["df"], day, token)
            if len(hhr_paths) != 48 or len(df_paths) != 1:
                daily_summary[day] = {"conclusive": "unavailable", "reason": f"hhr={len(hhr_paths)} df={len(df_paths)} (need 48+1)"}
                continue
            timed: list[tuple[Any, tuple[Fraction | None, ...]]] = []
            shape: tuple[int, ...] | None = None
            for path in hhr_paths:
                field = read_precipitation_cal(path, stride=STRIDE)
                shape = shape or field.shape
                if field.shape != shape:
                    raise ValueError("half-hourly grid shapes differ")
                timed.append((field.observed_time, sliced_flat(field)))
                del field
            timed.sort(key=lambda item: item[0])
            if len({when for when, _ in timed}) != 48:
                daily_summary[day] = {"conclusive": "unavailable", "reason": "half-hourly times are not 48 distinct instants"}
                continue
            daily_field = read_precipitation_cal(df_paths[0], stride=STRIDE)
            if daily_field.shape != shape:
                raise ValueError("daily grid shape differs from half-hourly")
            daily_flat = sliced_flat(daily_field)
            del daily_field
            result = check_daily_grid([flat for _, flat in timed], daily_flat)
            counts: dict[str, int] = {}
            for cell in result.cells:
                counts[cell.status] = counts.get(cell.status, 0) + 1
            counterexample = result.counterexample
            daily_summary[day] = {
                "conclusive": "ok",
                "cellsSampled": len(result.cells),
                "countsByStatus": counts,
                "firstCounterexampleCell": counterexample.cell_index if counterexample else None,
            }
            print(f"daily {day}: {counts}", flush=True)
        except Exception as error:
            daily_summary[day] = {"conclusive": "unavailable", "reason": f"{type(error).__name__}: {error}"[:200]}
            print(f"daily {day}: unavailable ({type(error).__name__})", flush=True)

    monthly_summary: dict[str, Any] = {"conclusive": "unavailable", "reason": "not run"}
    try:
        year, month = MONTHLY_MONTH.split("-")
        import calendar as _calendar

        days_in_month = _calendar.monthrange(int(year), int(month))[1]
        daily_flats: list[tuple[Fraction | None, ...]] = []
        shape = None
        for dom in range(1, days_in_month + 1):
            day = f"{MONTHLY_MONTH}-{dom:02d}"
            df_paths = granule_files(args.cache_dir, "df", concepts["df"], day, token)
            if len(df_paths) != 1:
                raise ValueError(f"{day}: {len(df_paths)} daily granules (need 1)")
            field = read_precipitation_cal(df_paths[0], stride=STRIDE)
            shape = shape or field.shape
            if field.shape != shape:
                raise ValueError("daily grid shapes differ within month")
            daily_flats.append(sliced_flat(field))
            del field
        mo_paths = granule_files(args.cache_dir, "mo", concepts["mo"], f"{MONTHLY_MONTH}-01", token)
        # CMR temporal on the 1st overlaps the monthly granule starting that
        # day; an adjacent month can also overlap the boundary, so select by
        # the YYYYMMDD start embedded in the granule title.
        mo_paths = [p for p in mo_paths if f"{year}{month}01" in p.name]
        if len(mo_paths) != 1:
            raise ValueError(f"monthly granules for {MONTHLY_MONTH}: {len(mo_paths)} (need 1)")
        monthly_field = read_precipitation_cal(mo_paths[0], stride=STRIDE)
        if monthly_field.shape != shape:
            raise ValueError("monthly grid shape differs from daily")
        monthly_flat = sliced_flat(monthly_field)
        del monthly_field
        # The published monthly value is a mean rate (mm/hr); the claim
        # compares accumulations, so convert with the pilot's factor
        # generalised: hours in month = 24 * days in month.
        monthly_factor = 24 * days_in_month
        counts_m: dict[str, int] = {}
        for index, monthly_value in enumerate(monthly_flat):
            if monthly_value is None:
                counts_m["UNAVAILABLE_NO_MONTHLY"] = counts_m.get("UNAVAILABLE_NO_MONTHLY", 0) + 1
                continue
            series = [flat[index] for flat in daily_flats]
            result_m = check_monthly(series, monthly_value * monthly_factor)
            counts_m[result_m.status] = counts_m.get(result_m.status, 0) + 1
        monthly_summary = {"conclusive": "ok", "month": MONTHLY_MONTH, "cellsSampled": len(monthly_flat), "countsByStatus": counts_m}
        print(f"monthly {MONTHLY_MONTH}: {counts_m}", flush=True)
    except Exception as error:
        monthly_summary = {"conclusive": "unavailable", "reason": f"{type(error).__name__}: {error}"[:200]}
        print(f"monthly {MONTHLY_MONTH}: unavailable ({type(error).__name__}: {error})", flush=True)

    summary = {
        "kind": "imerg-real-audit",
        "schemaVersion": 1,
        "stride": STRIDE,
        "daily": daily_summary,
        "monthly": monthly_summary,
    }
    out_path = args.out or (args.cache_dir / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
