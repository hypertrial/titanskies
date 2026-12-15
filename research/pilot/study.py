"""Pilot-specific immutable sampling protocol. Analysis versions are separate."""

import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from research.archive import write_once
from research.protocol import ROOT, digest, sha

from .sampling import SEED, TARGETS, inventory, selection
from .transfer import INITIAL, RETAIN, TEMP, TOTAL, Blocked

SOURCES = {
    "goes": "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf",
    "imagery": "https://www.goes-r.gov/downloads/resources/documents/Beginners_Guide_to_GOES-R_Series_Data.pdf",
    "landsat": "https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands",
    "imerg": "https://gpm.nasa.gov/sites/default/files/2023-07/IMERG_TechnicalDocumentation_final_230713.pdf",
    "viirs": "https://www.earthdata.nasa.gov/s3fs-public/2024-07/VIIRS_C2_AF-375m_User_Guide_1.0.pdf",
    "lightning": "https://www.ncei.noaa.gov/sites/default/files/2021-08/GOES-17_GLM_Provisional_ReadMe.pdf",
}
PROTOCOL = {
    "seed": SEED,
    "targets": TARGETS,
    "references": SOURCES,
    "budgets": [INITIAL, TOTAL, RETAIN, TEMP],
    "external": (
        "Landsat C2 T1 10 pairs each L8/9 diverse scenes; IMERG Final 07 Feb 2024 [25,32) N [-97,-87) E, "
        "spatial block holdout; VNP/VJ114IMG 002 50 each 2025–26 over GOES, up to 20 matches within 300 s"
    ),
    "criteria": (
        "Metadata + documented eligible population + independent calculations + rounding/clipping proof. "
        "Unknowns exploratory. Cross-satellite differences exploratory only."
    ),
    "primary": (
        "DMW layer sums vs good published vectors; Rad→CMI residuals; QA preservation; GLM tree and energy; "
        "FDCM positive grid vs zero minimum under both interpretations; ACM counts; bounded IMERG adjustment; "
        "VIIRS fire mask records."
    ),
    "follow": (
        "Preselected same stratum extras, one round <=25 percent, independent proof or same anomaly in 3 "
        "screen groups. Exclude prior discovery, no holdout targeting."
    ),
    "hold": (
        "Separate hour blocks, exclude discovery hour 18 UTC for May examples. Prior positive controls "
        "excluded from confirmation. 10% matched independent controls minimum 1 per stratum."
    ),
}


def freeze(folder: Path, workers: int) -> dict[str, Any]:
    path = folder / "plan.json"
    if path.exists():
        return read(folder)
    data = inventory(folder, workers)
    units, extras = selection(data)
    assert len(set(u["id"] for u in units + extras)) == len(units + extras)
    summary = dict(counts=dict(Counter(u["product"] for u in units)), bytes=sum(a["size"] for u in units for a in u["assets"]))
    guide = folder.parent / "noaa-guide.pdf"
    plan = dict(
        protocol=PROTOCOL,
        head=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        guide=sha(guide) if guide.exists() else None,
        lock=sha(ROOT / "uv.lock"),
        sampling=sha(Path(__file__).with_name("sampling.py")),
        inventory=digest({"/".join(k): digest(v) for k, v in data.items()}),
        summary=summary,
        units=units,
        extras=extras,
    )
    if summary["bytes"] > INITIAL // 2:
        raise Blocked("Review GOES estimate before reserving external allocations")
    write_once(path, json.dumps(plan, sort_keys=True).encode())
    write_once(folder / "plan.sha256", sha(path).encode())
    return plan


def read(folder: Path) -> dict[str, Any]:
    path = folder / "plan.json"
    if sha(path) != (folder / "plan.sha256").read_text().strip():
        raise ValueError("Frozen pilot changed")
    plan = json.loads(path.read_bytes())
    if plan["protocol"] != PROTOCOL:
        raise ValueError("Protocol mismatch")
    return plan
