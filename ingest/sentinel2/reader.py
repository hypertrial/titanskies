"""Reader for Sentinel-2 L2A SCL band + MTD_TL.xml tile metadata.

The SCL band is read with rasterio (GDAL handles JPEG2000), falling back
to tifffile. ``MTD_TL.xml`` class percentages are mapped by the
element names pinned on a real file in Dec 2026 (see ``_CLASS_KEYWORDS``).
``CLOUDY_PIXEL_PERCENTAGE`` and ``SNOW_PIXEL_PERCENTAGE`` are
Level-1C cloud-mask fields, not SCL percentages, and are never mapped to
classes; the former is carried as a diagnostic only. MTD_TL.xml carries
no processing-baseline element (pinned Dec 2026); callers take the
baseline from STAC processing metadata.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

# Element names pinned on a real MTD_TL.xml (Dec 2026 pre-flight, baseline
# 05.11): CAST_SHADOW_PERCENTAGE, CLOUD_SHADOW_PERCENTAGE,
# VEGETATION_PERCENTAGE, NOT_VEGETATED_PERCENTAGE, WATER_PERCENTAGE,
# UNCLASSIFIED_PERCENTAGE, MEDIUM_PROBA_CLOUDS_PERCENTAGE,
# HIGH_PROBA_CLOUDS_PERCENTAGE, THIN_CIRRUS_PERCENTAGE, SNOW_ICE_PERCENTAGE.
_CLASS_KEYWORDS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (5, ("NOT_VEGETATED", "NOT-VEGETATED", "UNVEGETATED")),
    (2, ("CAST_SHADOW",)),
    (3, ("CLOUD_SHADOW",)),
    (4, ("VEGETATION",)),
    (6, ("WATER",)),
    (7, ("UNCLASSIFIED",)),
    (8, ("MEDIUM_PROBA", "CLOUD_MEDIUM", "MEDIUM_PROBABILITY", "MEDIUM_PROB_CLOUD")),
    (9, ("HIGH_PROBA", "CLOUD_HIGH", "HIGH_PROBABILITY", "HIGH_PROB_CLOUD")),
    (10, ("THIN_CIRRUS", "CIRRUS")),
    (11, ("SNOW_ICE", "ICE_SNOW")),
)


class Sentinel2ReadError(ValueError):
    """A required Sentinel-2 SCL/metadata input is missing or unreadable."""


@dataclass(frozen=True)
class TileMetadata:
    percentages: dict[int, Fraction]
    percentage_decimals: int
    baseline: tuple[int, int] | None
    cloudy_pixel_percentage: Fraction | None


def read_scl_band(path: str | Path) -> np.ndarray:
    """Read the SCL band (any GDAL/tifffile readable raster) as an array."""
    try:
        import rasterio

        with rasterio.open(str(path)) as src:
            return np.asarray(src.read(1))
    except Exception:
        try:
            import tifffile
        except ImportError as error:
            raise Sentinel2ReadError(
                "rasterio/GDAL and tifffile are both unavailable to read the SCL band; "
                "install the research extra (`uv sync --extra research`)"
            ) from error
        return np.asarray(tifffile.imread(str(path)))


def _parse_baseline(text: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)\.(\d+)", text.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def parse_tile_metadata(path: str | Path) -> TileMetadata:
    try:
        root = ET.parse(str(path)).getroot()
    except Exception as error:
        raise Sentinel2ReadError(f"cannot parse tile metadata {path}: {type(error).__name__}: {error}") from error
    percentages: dict[int, Fraction] = {}
    decimals = 0
    baseline: tuple[int, int] | None = None
    cloudy: Fraction | None = None
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].upper()
        text = (element.text or "").strip()
        if not text:
            continue
        if "BASELINE" in tag and baseline is None:
            baseline = _parse_baseline(text)
        if tag == "CLOUDY_PIXEL_PERCENTAGE":
            try:
                cloudy = Fraction(text)
            except ValueError:
                cloudy = None
            continue
        if tag == "SNOW_PIXEL_PERCENTAGE":
            continue  # Level-1C cloud-mask field, not the SCL class percentage
        if "PERCENT" not in tag:
            continue
        for class_id, keywords in _CLASS_KEYWORDS:
            if class_id in percentages:
                continue
            if any(keyword in tag for keyword in keywords):
                try:
                    value = Fraction(text)
                except ValueError:
                    break
                percentages[class_id] = value
                if "." in text:
                    decimals = max(decimals, len(text.rsplit(".", 1)[1]))
                break
    return TileMetadata(percentages=percentages, percentage_decimals=decimals, baseline=baseline, cloudy_pixel_percentage=cloudy)
