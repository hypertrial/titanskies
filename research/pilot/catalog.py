"""Select revision-specific external inputs using public USGS STAC and NASA CMR."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit

from research.archive import write_once
from research.protocol import digest, sha

from .sampling import rank, unit
from .transfer import Blocked, authorize, fetch

MIB = 1 << 20
SITES = [(-60, -3), (31, 30), (139, 35), (-123, 48), (-150, 63), (14, 23), (35, -2), (86, 28), (-98, 37), (151, -34)]


def get(folder: Any, base: Any, **params: Any) -> Any:
    url = base + "?" + urlencode(params, safe=",:/")
    path = folder / "catalog" / (digest(url) + ".json")
    if not path.exists():
        raw = fetch(folder, url, 16 * MIB)
        json.loads(raw)
        write_once(path, raw)
    return json.loads(path.read_bytes())


def asset(url: Any, cap: Any, name: Any = None) -> Any:
    authorize(url)
    if urlsplit(url).query and urlsplit(url).hostname != "opendap.earthdata.nasa.gov":
        raise ValueError("Unexpected catalog query")
    return dict(name=name or urlsplit(url).path.split("/")[-1], url=url, size=cap)


def landsat(folder: Any) -> Any:
    def site(item: Any) -> Any:
        idx, (x, y) = item
        month = 1 + idx % 8

        def scenes(level: Any) -> Any:
            data = get(
                folder,
                "https://landsatlook.usgs.gov/stac-server/search",
                collections=level,
                limit=100,
                bbox=f"{x},{y},{x + 0.25},{y + 0.25}",
                datetime=f"2025-{month:02}-01T00:00:00Z/2025-{month + 3:02}-28T23:59:59Z",
            )
            return {
                r["id"][:4] + r["id"][9:25]: r
                for r in data["features"]
                if re.fullmatch(r"LC0[89]_L[12]\w\w_\d{6}_\d{8}_\d{8}_02_T1(?:_SR)?", r["id"])
            }

        left, right = scenes("landsat-c2l1"), scenes("landsat-c2l2-sr")
        results = []
        for sensor in ("LC08", "LC09"):
            keys = sorted([k for k in left.keys() & right.keys() if k.startswith(sensor)], key=rank)
            if keys:
                k = keys[0]
                ls = [
                    asset(scene["assets"][band]["href"], cap)
                    for band, cap in (("qa_pixel", 32 * MIB), ("qa_radsat", 16 * MIB), ("MTL.json", MIB))
                    for scene in (left[k], right[k])
                ]
                results.append(unit("landsat", [ls[i] for i in (0, 2, 1, 3, 4, 5)], sensor + f"/site{idx}", idx in (2, 7)))
        return results

    with ThreadPoolExecutor(3) as pool:
        return [u for group in pool.map(site, enumerate(SITES)) for u in group]


def granules(folder: Any, sn: Any, v: Any, start: Any, end: Any, **opts: Any) -> Any:
    return get(
        folder,
        "https://cmr.earthdata.nasa.gov/search/granules.json",
        short_name=sn,
        version=v,
        temporal=start + "T00:00:00Z," + end + "T23:59:59Z",
        **opts,
    )["feed"]["entry"]


def swath(name: str) -> tuple[str, datetime]:
    match = re.fullmatch(r"(VNP14IMG|VJ114IMG)\.A(\d{7})\.(\d{4})\.002\.\d+\.nc", name)
    if not match:
        raise ValueError("Unexpected VIIRS granule")
    return match[1], datetime.strptime(match[2] + match[3], "%Y%j%H%M")


def viirs(folder: Any) -> Any:
    days = (
        "2025-05-09",
        "2025-05-18",
        "2025-05-22",
        "2025-05-27",
        "2025-08-01",
        "2025-11-04",
        "2026-01-20",
        "2026-04-15",
        "2026-07-13",
        "2026-10-23",
    )
    result = []
    used = set()
    held = {days[3], days[8]}
    # Allocate withheld days for both sensors before allowing fallback in screening.
    for i in (3, 8, 0, 1, 2, 4, 5, 6, 7, 9):
        day = days[i]
        hold = i in (3, 8)
        for sensor in ("VNP14IMG", "VJ114IMG"):
            choices: dict[tuple[str, datetime], dict[str, Any]] = {}
            for delta in (0, 1, -1, 7, -7, 14, -14, 28, -28, 42, -42):
                other = (datetime.fromisoformat(day) + timedelta(days=delta)).date().isoformat()
                if not hold and other in held:
                    continue
                for row in granules(folder, sensor, "002", other, other, page_size=100, bounding_box="-127,24,-67,51"):
                    for link in row.get("links", []):
                        href = link.get("href", "")
                        if not (href.startswith("https://") and href.endswith(".nc") and sensor in href):
                            continue
                        source = asset(href, 128 * MIB)
                        key = swath(source["name"])
                        actual = key[1].date().isoformat()
                        if (
                            key[0] == sensor
                            and key not in used
                            and (hold or actual not in held)
                            and (key not in choices or choices[key]["name"] < source["name"])
                        ):
                            choices[key] = source
                if len(choices) >= 5:
                    break
            buckets: list[list[dict[str, Any]]] = [[], []]
            for (_, stamp), source in choices.items():
                buckets[int(stamp.hour >= 13)].append(source)
            for b in buckets:
                b.sort(key=lambda a: rank(a["name"]))
            for j in range(5):
                pool = buckets[(i + j) % 2] or buckets[1 - (i + j) % 2]
                if pool:
                    source = pool.pop()
                    key = swath(source["name"])
                    used.add(key)
                    if hold:
                        held.add(key[1].date().isoformat())
                    result.append(unit("viirs", [source], sensor + "/" + day, hold))
    return result


def imerg(folder: Any) -> Any:
    inputs = []
    for product in ("GPM_3IMERGHH", "GPM_3IMERGDF", "GPM_3IMERGM"):

        def subset(i: Any, product: Any = product) -> Any:
            day = f"2024-02-{i:02}"
            rows = granules(folder, product, "07", day, day, page_size=60)
            items = {}
            for r in rows:
                name = r["title"].split(":")[-1]
                if not re.search(rf"\.202402{i:02}-S\d{{6}}-", name) or "V07B" not in name:
                    continue
                base = next(
                    (
                        x["href"]
                        for x in r["links"]
                        if x["href"].startswith("https://opendap.earthdata.nasa.gov/collections/") and "/granules/" in x["href"]
                    ),
                    None,
                )
                if not base:
                    continue
                expr = "/Grid/time;/Grid/lon[830:929];/Grid/lat[1150:1219];/Grid/precipitation[0][830:929][1150:1219]"
                if product.endswith("HH"):
                    expr += ";/Grid/Intermediate/precipitationUncal[0][830:929][1150:1219]"
                url = base + ".dap.nc4?" + urlencode({"dap4.ce": expr})
                items[name] = asset(url, 2 * MIB, product + ".07_" + name + ".nc4")
            return [items[n] for n in sorted(items)]

        with ThreadPoolExecutor(3) as pool:
            items = [a for group in pool.map(subset, range(1, 2 if product.endswith("GM") else 30)) for a in group]
        if len(items) != {"GPM_3IMERGHH": 1392, "GPM_3IMERGDF": 29, "GPM_3IMERGM": 1}[product]:
            raise Blocked(f"{product}: {len(items)} compatible granules")
        inputs.extend(items)
    return [unit("imerg", inputs, "Gulf/2024-02")]


def external(folder: Any) -> Any:
    out = []
    errors = {}
    for product, fn in (("landsat", landsat), ("viirs", viirs), ("imerg", imerg)):
        path = folder / (("viirs-supplemented" if product == "viirs" else product) + ".json")
        try:
            if not path.exists():
                data = fn(folder)
                if not data:
                    raise Blocked("No matched inputs")
                write_once(path, json.dumps(data).encode())
                write_once(path.with_suffix(".sha256"), sha(path).encode())
            if sha(path) != path.with_suffix(".sha256").read_text():
                raise ValueError("Catalog seal changed")
            out.extend(json.loads(path.read_bytes()))
        except (Blocked, KeyError, ValueError) as e:
            errors[product] = str(e) if isinstance(e, Blocked) else type(e).__name__
    return out, errors


def overlap_units(folder: Any, units: Any) -> Any:
    """Pair the nearest compatible CONUS scan for up to twenty screened swaths."""
    from datetime import UTC

    from .sampling import latest, listing, timestamp

    path = folder / "overlap.json"
    if path.exists():
        if sha(path) != path.with_suffix(".sha256").read_text():
            raise ValueError("Modified pairing inventory")
        return json.loads(path.read_bytes())
    found = []
    seen = set()
    for u in sorted(units, key=lambda u: rank(u["id"])):
        if u["product"] != "viirs" or u["phase"] != "screen":
            continue
        src = u["assets"][0]
        center = datetime.strptime(src["name"].split(".")[1][1:] + src["name"].split(".")[2], "%Y%j%H%M").replace(tzinfo=UTC) + timedelta(
            minutes=3
        )
        choices = []
        for sat in ("G18", "G19"):
            for hour in sorted({(center + timedelta(minutes=i)).strftime("%Y%m%d%H") for i in (-8, 4)}):
                for a in latest(listing(folder, (sat, "ABI-L2-FDCC", hour))):
                    start = timestamp(a["start"])
                    dt = abs((center - (start + (timestamp(a["end"]) - start) / 2)).total_seconds())
                    if dt <= 300 and a["name"] not in seen:
                        choices.append((dt, rank(a["name"]), a))
        if choices:
            selected = min(choices)[-1]
            seen.add(selected["name"])
            found.append(unit("overlap", [src, selected], u["stratum"] + "/" + selected["sat"]))
        if len(found) == 20:
            break
    write_once(path, json.dumps(found).encode())
    write_once(path.with_suffix(".sha256"), sha(path).encode())
    return found
