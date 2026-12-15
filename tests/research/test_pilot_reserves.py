import json
from pathlib import Path
from urllib.parse import urlencode

from research.pilot.reserves import reserves
from research.pilot.sampling import unit
from research.protocol import digest


def cache(folder: Path, base: str, params: dict, data: dict) -> None:
    path = folder / "catalog" / (digest(base + "?" + urlencode(params, safe=",:/")) + ".json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data))


def test_viirs_reserves_exclude_frozen_and_holdout_days(tmp_path: Path) -> None:
    sensor = "VNP14IMG"
    names = [f"{sensor}.A2025129.{hour:04}.002.2025130000000.nc" for hour in range(30)]
    names.append(f"{sensor}.A2025130.1200.002.2025131000000.nc")
    rows = [{"title": n, "links": [{"href": f"https://data.lpdaac.earthdatacloud.nasa.gov/x/{n}"}]} for n in names]
    params = dict(
        short_name=sensor, version="002", temporal="2025-05-09T00:00:00Z,2025-05-09T23:59:59Z", page_size=100, bounding_box="-127,24,-67,51"
    )
    cache(tmp_path, "https://cmr.earthdata.nasa.gov/search/granules.json", params, {"feed": {"entry": rows}})
    screen = unit("viirs", [dict(name=names[0])], sensor + "/2025-05-09")
    hold = unit("viirs", [dict(name=names[-1])], sensor + "/2025-05-10", True)
    out = reserves(tmp_path, [screen, hold], "viirs")
    assert len(out) == 25
    assert out == reserves(tmp_path, [screen, hold], "viirs")
    assert all(u["phase"] == "expansion" and u["stratum"] == screen["stratum"] for u in out)
    assert all(u["assets"][0]["name"] not in {names[0], names[-1]} for u in out)


def test_absent_cache_and_other_product_do_not_fetch(tmp_path: Path) -> None:
    sample = unit("landsat", [dict(name="sample")], "LC08/site0")
    assert reserves(tmp_path, [sample], "landsat") == []
    assert reserves(tmp_path, [sample], "imerg") == []
