"""Landsat Collection 2 QA diagnostics on matched scene products."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import tifffile


def _group(obj: dict) -> dict:
    return obj.get("LANDSAT_METADATA_FILE", obj)


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 6:
        raise ValueError("Landsat requires four QA bands and two MTL JSON files")
    left, right = (_group(json.loads(Path(p).read_text())) for p in paths[4:])
    lprod, rprod = (x.get("PRODUCT_CONTENTS", {}) for x in (left, right))
    lrec, rrec = (x.get("LEVEL1_PROCESSING_RECORD", {}) for x in (left, right))
    lid = str(lprod.get("LANDSAT_SCENE_ID") or lrec.get("LANDSAT_SCENE_ID") or "")
    rid = str(rprod.get("LANDSAT_SCENE_ID") or rrec.get("LANDSAT_SCENE_ID") or "")
    l1_product = str(lprod.get("LANDSAT_PRODUCT_ID") or "")
    r1_product = str(rrec.get("LANDSAT_PRODUCT_ID") or "")
    same_lineage = bool(l1_product and r1_product and l1_product == r1_product)
    lproj, rproj = (x.get("PROJECTION_ATTRIBUTES") for x in (left, right))
    keys = ("MAP_PROJECTION", "DATUM", "ELLIPSOID", "UTM_ZONE", "GRID_CELL_SIZE_REFLECTIVE")
    if not lid or lid != rid or not lproj or not rproj or any(lproj.get(k) != rproj.get(k) for k in keys):
        return [
            {
                "rule": "landsat.lineage",
                "status": "inconclusive",
                "reason": "Scene identity or grid metadata do not establish a matched pair.",
                "details": {"left_scene": lid, "right_scene": rid},
            }
        ]

    def read(path: Path) -> np.ndarray:
        if independent:
            import rasterio

            with rasterio.open(path) as src:
                return src.read(1)
        return tifffile.imread(path)

    import rasterio

    signatures = []
    for path in paths[:4]:
        with rasterio.open(path) as src:
            if not src.crs:
                return [{"rule": "landsat.grid", "status": "inconclusive", "reason": "TIFF CRS is missing.", "details": {}}]
            signatures.append((src.crs, src.transform, src.width, src.height))
    if any(sig != signatures[0] for sig in signatures):
        return [{"rule": "landsat.grid", "status": "inconclusive", "reason": "TIFF coordinate grids differ.", "details": {}}]
    arrays = [read(Path(p)) for p in paths[:4]]
    if any(a.shape != arrays[0].shape for a in arrays) or any(a.ndim != 2 for a in arrays):
        return [
            {"rule": "landsat.grid", "status": "inconclusive", "reason": "Band grids are not the same shape.", "details": {"scene": lid}}
        ]
    result = []
    for name, a, b in (("pixel", arrays[0], arrays[2]), ("radsat", arrays[1], arrays[3])):
        count = int(a.size - (a == b).sum()) if independent else int(np.count_nonzero(a != b))
        result.append(
            {
                "rule": "landsat." + name + ".preserved",
                "status": ("candidate" if same_lineage else "exploratory") if count else ("consistent" if same_lineage else "inconclusive"),
                "reason": "Collection 2 QA band is documented as carried through unchanged.",
                "reported": count,
                "calculated": 0,
                "units": "pixels",
                "details": {"scene": lid, "pixels": int(a.size), "l1_product": l1_product, "l2_input_product": r1_product},
            }
        )
    # The clear bit is defined as cloud and dilated cloud both unset, for non-fill pixels.
    spacecraft = str(left.get("IMAGE_ATTRIBUTES", {}).get("SPACECRAFT_ID", ""))
    if spacecraft not in ("LANDSAT_8", "LANDSAT_9"):
        result.append(
            {
                "rule": "landsat.clear_bit",
                "status": "inconclusive",
                "reason": "Spacecraft identity is missing or outside Landsat 8 and 9.",
                "details": {"spacecraft": spacecraft},
            }
        )
        return result
    qa = arrays[0].astype(np.uint16)
    good = (qa & 1) == 0
    clear = (qa & (1 << 6)) != 0
    expect = (qa & ((1 << 1) | (1 << 3))) == 0
    if independent:
        count = int((((qa % 2) == 0) & (((qa // 64) % 2) != ((qa & 10) == 0))).sum())
    else:
        count = int(np.count_nonzero(good & (clear != expect)))
    result.append(
        {
            "rule": "landsat.clear_bit",
            "status": "candidate" if count else "consistent",
            "reason": "Clear bit should agree with cloud and dilated-cloud bits.",
            "reported": count,
            "calculated": 0,
            "units": "pixels",
            "details": {"scene": lid, "eligible_pixels": int(good.sum())},
        }
    )
    return result
