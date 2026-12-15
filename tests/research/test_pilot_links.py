from pathlib import Path

import netCDF4
from research.pilot import lightning


def test_incomplete_and_empty_lightning_links_are_inconclusive(tmp_path: Path) -> None:
    files = [tmp_path / f"{i}.nc" for i in range(3)]
    for path in files:
        with netCDF4.Dataset(path, "w") as ds:
            ds.createDimension("events", 2)
            ds.createDimension("groups", 1)
            ds.createDimension("flashes", 0)
            parent = ds.createVariable("event_parent_group_id", "i4", ("events",), fill_value=-1)
            parent[:] = [3, -1]
            ds.createVariable("group_id", "i4", ("groups",))[:] = [3]
            ds.createVariable("group_parent_flash_id", "i4", ("groups",), fill_value=-1)[:] = [-1]
            ds.createVariable("flash_id", "i4", ("flashes",))
    for independent in (False, True):
        rows = {r["rule"]: r for r in lightning.analyze(files, independent)}
        event = rows["event_parent_link"]
        assert event["status"] == "inconclusive"
        assert event["details"]["excluded_child_ids"] == 1
        assert rows["group_parent_link"]["status"] == "inconclusive"
