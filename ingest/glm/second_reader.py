"""Independent GLM raw-file reader for Bettong's second-reader protocol.

The adjacent, contract-pinned ``glm-units.json`` supplies the fixed population and
supplier MD5s. This program uses h5py directly and does not import TitanSkies.
Its Python executable and installed dependencies must also be recorded by the
operator: Bettong pins the executable, not the packages it loads.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def read_file(path: Path, supplier: str | None) -> tuple[dict[str, str], dict[str, str] | None, str]:
    import h5py
    import numpy as np

    with path.open("rb") as handle:
        md5 = hashlib.file_digest(handle, "md5").hexdigest()
    checksum = "missing" if supplier is None else "valid" if md5 == supplier else "different"
    scalars = ("event_count", "group_count", "flash_count")
    ids = ("event_id", "group_id", "flash_id", "event_parent_group_id", "group_parent_flash_id")
    try:
        with h5py.File(path, "r") as handle:
            numbers = [int(np.asarray(handle[name][()]).reshape(-1)[0]) for name in scalars]
            arrays = [np.asarray(handle[name][...]).astype(np.int64) for name in ids]
    except (OSError, RuntimeError, KeyError, IndexError):
        return (
            {"scalar_event_count": "", "scalar_group_count": "", "scalar_flash_count": "", "supplier_checksum": checksum},
            None,
            "UNAVAILABLE",
        )
    event, group, flash, event_parent, group_parent = arrays
    unique_event, unique_group, unique_flash = (np.unique(a) for a in (event, group, flash))
    event_parent, group_parent = np.unique(event_parent), np.unique(group_parent)
    counts = [
        event.size,
        group.size,
        flash.size,
        unique_event.size,
        unique_group.size,
        unique_flash.size,
        np.count_nonzero(~np.isin(event_parent, unique_group)),
        np.count_nonzero(~np.isin(unique_group, event_parent)),
        np.count_nonzero(~np.isin(group_parent, unique_flash)),
        np.count_nonzero(~np.isin(unique_flash, group_parent)),
    ]
    names = (
        "events",
        "groups",
        "flashes",
        "unique_events",
        "unique_groups",
        "unique_flashes",
        "dangling_event_parents",
        "orphan_groups",
        "dangling_group_parents",
        "unused_flashes",
    )
    reported = dict(zip(("scalar_event_count", "scalar_group_count", "scalar_flash_count"), map(str, numbers), strict=True))
    reported["supplier_checksum"] = checksum
    consistent = numbers == counts[:3] and counts[:3] == counts[3:6] and not any(counts[6:])
    verdict = "SAT" if consistent else "UNSAT" if checksum == "valid" else "UNKNOWN"
    return reported, {"row_id": "arrays", **dict(zip(names, map(str, counts), strict=True))}, verdict


def main(job_path: str) -> None:
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    frame = json.loads(Path(__file__).with_name("glm-units.json").read_text(encoding="utf-8"))
    all_units = [*frame["units"], *frame["golden_units"], *frame.get("example_units", [])]
    units = {unit["sha256"]: unit for unit in all_units}
    if len(units) != len(all_units) or len({unit["file"] for unit in all_units}) != len(all_units):
        raise ValueError("duplicate source digest or unit name in GLM frame")
    with Path(job["output"]).open("w", encoding="utf-8") as output:

        def write(kind: str, *body: object) -> None:
            output.write(json.dumps({kind: list(body)}, separators=(",", ":")) + "\n")

        verdicts = {}
        for source in job["sources"]:
            unit = units[source["sha256"]]
            reported, counts, verdict = read_file(Path(source["path"]), unit["supplier_checksum"])
            write("rows", unit["file"], "scalars", source["sha256"], [reported])
            if counts is not None:
                write("rows", unit["file"], "arrays", source["sha256"], [counts])
            verdicts[unit["file"]] = verdict
        for claim in job["claims"]:
            write("pairs", claim["id"], [unit["file"] for unit in frame["units"]])
            if job["verdicts"] and claim["check"] == "lab":
                write("verdicts", claim["id"], verdicts)


if __name__ == "__main__":
    main(sys.argv[-1])
