"""Select unobserved external follow-up candidates from cached catalog responses."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from research.protocol import digest

from .catalog import MIB, SITES, asset, swath
from .sampling import rank, unit


def _cached(folder: Path, base: str, **params: Any) -> dict[str, Any]:
    url = base + "?" + urlencode(params, safe=",:/")
    path = folder / "catalog" / (digest(url) + ".json")
    if not path.is_file():
        return {}
    return json.loads(path.read_bytes())


def reserves(folder: Path, units: list[dict[str, Any]], product: str) -> list[dict[str, Any]]:
    """Choose seeded candidates from screening strata, excluding every frozen input.

    Missing cached responses are treated as coverage gaps and never fetched. The caller
    must seal these candidates before evaluating screening outcomes.
    """
    if product not in ("landsat", "viirs"):
        return []
    existing_names = {a["name"] for u in units for a in u["assets"]}
    strata = {u["stratum"] for u in units if u["product"] == product and u["phase"] == "screen"}
    holdout_strata = {u["stratum"] for u in units if u["product"] == product and u["phase"] == "holdout"}
    candidates: list[dict[str, Any]] = []
    if product == "landsat":
        for idx, (x, y) in enumerate(SITES):
            month = 1 + idx % 8
            collections = []
            for collection in ("landsat-c2l1", "landsat-c2l2-sr"):
                data = _cached(
                    folder,
                    "https://landsatlook.usgs.gov/stac-server/search",
                    collections=collection,
                    limit=100,
                    bbox=f"{x},{y},{x + 0.25},{y + 0.25}",
                    datetime=f"2025-{month:02}-01T00:00:00Z/2025-{month + 3:02}-28T23:59:59Z",
                )
                collections.append(
                    {
                        r["id"][:4] + r["id"][9:25]: r
                        for r in data.get("features", [])
                        if re.fullmatch(r"LC0[89]_L[12]\w\w_\d{6}_\d{8}_\d{8}_02_T1(?:_SR)?", r["id"])
                    }
                )
            left, right = collections
            for sensor in ("LC08", "LC09"):
                label = f"{sensor}/site{idx}"
                if label not in strata or label in holdout_strata:
                    continue
                for key in sorted(left.keys() & right.keys(), key=rank):
                    if not key.startswith(sensor):
                        continue
                    try:
                        files = [
                            asset(scene["assets"][band]["href"], cap)
                            for band, cap in (("qa_pixel", 32 * MIB), ("qa_radsat", 16 * MIB), ("MTL.json", MIB))
                            for scene in (left[key], right[key])
                        ]
                    except (KeyError, ValueError):
                        continue
                    ordered = [files[i] for i in (0, 2, 1, 3, 4, 5)]
                    if not any(a["name"] in existing_names for a in ordered):
                        candidate = unit(product, ordered, label)
                        candidate["phase"] = "expansion"
                        candidates.append(candidate)
    else:
        # Exclude whole acquisition days reserved for confirmation. Neighboring
        # catalog dates may otherwise place a screening candidate in a holdout day.
        def day_of(name: str) -> str | None:
            match = re.search(r"\.A(\d{7})\.", name)
            return match.group(1) if match else None

        held_days = {day_of(a["name"]) for u in units if u["product"] == product and u["phase"] == "holdout" for a in u["assets"]}
        for label in sorted(strata - holdout_strata):
            sensor, day = label.split("/", 1)
            for delta in (0, 1, -1, 7, -7, 14, -14, 28, -28, 42, -42):
                date = (datetime.fromisoformat(day) + timedelta(days=delta)).date().isoformat()
                data = _cached(
                    folder,
                    "https://cmr.earthdata.nasa.gov/search/granules.json",
                    short_name=sensor,
                    version="002",
                    temporal=f"{date}T00:00:00Z,{date}T23:59:59Z",
                    page_size=100,
                    bounding_box="-127,24,-67,51",
                )
                for row in data.get("feed", {}).get("entry", []):
                    href = next(
                        (
                            x["href"]
                            for x in row.get("links", [])
                            if x.get("href", "").startswith("https://") and x["href"].endswith(".nc") and sensor in x["href"]
                        ),
                        None,
                    )
                    if not href:
                        continue
                    source = asset(href, 128 * MIB)
                    if source["name"] in existing_names or day_of(source["name"]) in held_days:
                        continue
                    candidate = unit(product, [source], label)
                    candidate["phase"] = "expansion"
                    candidates.append(candidate)
    selected: list[dict[str, Any]] = []
    used = set(existing_names)
    seen = {swath(a["name"]) for u in units if u["product"] == "viirs" for a in u["assets"]}
    for item in sorted(candidates, key=lambda u: rank(u["id"])):
        names = {a["name"] for a in item["assets"]}
        if product == "viirs":
            key = swath(item["assets"][0]["name"])
            if key in seen:
                continue
            seen.add(key)
        if not names & used:
            selected.append(item)
            used.update(names)
        if len(selected) == (5 if product == "landsat" else 25):
            break
    return selected
