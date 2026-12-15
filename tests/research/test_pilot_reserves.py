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


def test_viirs_fallback_preserves_requested_and_actual_dates_without_leakage(tmp_path, monkeypatch):
    from datetime import datetime

    from research.pilot import catalog, cli

    def granules(folder, sensor, version, day, end, **kwargs):
        if day == "2026-07-13":
            return []
        date = datetime.fromisoformat(day).strftime("%Y%j")
        # A held day can be returned by a neighboring screening query, and
        # multiple catalog revisions of the same observation are possible.
        days = [date, "2026195"] if day == "2025-05-09" else [date]
        return [
            {"links": [{"href": f"https://data.lpdaac.earthdatacloud.nasa.gov/{sensor}.A{d}.{i:04}.002.{revision}.nc"}]}
            for d in days
            for i in range(5)
            for revision in ("2026002000000", "2026001000000")
        ]

    monkeypatch.setattr(catalog, "granules", granules)
    units = catalog.viirs(tmp_path)
    names = [u["assets"][0]["name"] for u in units]
    assert len({catalog.swath(n) for n in names}) == len(units) == 100
    assert all(n.endswith(".2026002000000.nc") for n in names)
    fallback = [cli.source_entry(u) for u in units if cli.source_entry(u)["fallback"]]
    assert len(fallback) == 10
    assert all(u["phase"] == "holdout" and u["acquisition_utc"].startswith("2026-07-14") for u in fallback)


def test_imerg_does_not_drop_an_incomplete_daily_inventory(tmp_path, monkeypatch):
    import pytest
    from research.pilot import catalog
    from research.pilot.transfer import Blocked

    def granules(folder, product, version, day, end, **kwargs):
        count = 48 if product.endswith("HH") else int(day != "2024-02-29")
        return [
            {
                "title": f"3IMERG.{day.replace('-', '')}-S{i // 2:02}{i % 2 * 30:02}00-E.V07B.HDF5",
                "links": [{"href": "https://opendap.earthdata.nasa.gov/collections/test/granules/one"}],
            }
            for i in range(count)
        ]

    monkeypatch.setattr(catalog, "granules", granules)
    with pytest.raises(Blocked, match="3IMERGDF: 28"):
        catalog.imerg(tmp_path)
