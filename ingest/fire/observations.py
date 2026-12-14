from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

import numpy as np

# Value classifications. Priority: missing > invalid > clipped > zero > qualified.
MISSING = "missing"
INVALID = "invalid"
CLIPPED = "clipped"
ZERO = "zero"
QUALIFIED = "qualified"
PRESENT_CLASSIFICATIONS = frozenset({CLIPPED, ZERO, QUALIFIED})


ValidRange = tuple[Fraction | None, Fraction | None]


def outside_range(value: Fraction, bounds: ValidRange | None) -> bool:
    """Check only the bounds declared by the file."""
    if bounds is None:
        return False
    lower, upper = bounds
    return (lower is not None and value < lower) or (upper is not None and value > upper)


def fraction_exact(value: Any) -> Fraction:
    """Exact rational for a finite int/float32-representable numeric value.

    Raises ValueError/OverflowError for NaN/infinity; callers handling
    untrusted file values classify those separately (decoder INVALID).
    """
    if isinstance(value, Fraction):
        return value
    if isinstance(value, (int, np.integer)):
        return Fraction(int(value))
    return Fraction(float(value))


def float32_half_ulp(value: Fraction) -> Fraction:
    """Half the spacing of float32 at |value| (reported-statistic rounding)."""
    approximate = float(value)
    if approximate == 0.0:
        spacing = float(np.spacing(np.float32(0.0)))
    else:
        spacing = float(np.spacing(np.float32(approximate)))
    if not math.isfinite(spacing) or spacing <= 0:
        spacing = math.ulp(approximate)
    return Fraction(spacing) / 2


@dataclass(frozen=True)
class VariableMeta:
    name: str
    dtype: str
    units: str
    fill_value: Fraction | None
    scale_factor: Fraction | None
    add_offset: Fraction
    valid_min: Fraction | None
    valid_max: Fraction | None
    packed: bool

    @property
    def quantum(self) -> Fraction:
        if self.scale_factor is not None:
            return abs(self.scale_factor)
        return Fraction(0)

    def interval_half_width(self, decoded: Fraction | None) -> Fraction:
        if self.packed:
            return self.quantum / 2
        if decoded is None:
            return Fraction(0)
        return float32_half_ulp(decoded)


@dataclass(frozen=True)
class PixelValue:
    quantity: str
    raw: str
    decoded: Fraction | None
    interval_lo: Fraction | None
    interval_hi: Fraction | None
    classification: str

    @property
    def present(self) -> bool:
        return self.classification in PRESENT_CLASSIFICATIONS


@dataclass(frozen=True)
class FirePixel:
    row: int
    col: int
    mask: int
    dqf: int
    lat: float | None
    lon: float | None
    values: dict[str, PixelValue]

    @property
    def saturated_mask(self) -> bool:
        return self.mask in {11, 31}


@dataclass(frozen=True)
class ReportedStats:
    quantity: str
    units: str
    count: int | None
    minimum: Fraction | None
    maximum: Fraction | None
    mean: Fraction | None
    minimum_raw: str | None = None
    maximum_raw: str | None = None
    mean_raw: str | None = None
    minimum_valid_range: ValidRange | None = None
    maximum_valid_range: ValidRange | None = None
    mean_valid_range: ValidRange | None = None
    minimum_status: str = "valid"
    maximum_status: str = "valid"
    mean_status: str = "valid"

    def valid_stat(self, name: str) -> Fraction | None:
        """Return a statistic only when it is valid under its own metadata."""
        value: Fraction | None = getattr(self, name)
        valid_range: ValidRange | None = getattr(self, f"{name}_valid_range")
        if value is None or getattr(self, f"{name}_status") != "valid":
            return None
        if outside_range(value, valid_range):
            return None
        return value


@dataclass(frozen=True)
class ScanObservation:
    source_url: str
    sha256: str
    satellite: str
    platform_id: str
    product_id: str
    scene_id: str
    dataset_name: str
    scan_start: str | None
    scan_end: str | None
    created: str | None
    sensing_time: str | None
    height: int
    width: int
    variables: dict[str, VariableMeta]
    reported: dict[str, ReportedStats]
    pixels: tuple[FirePixel, ...]
    global_attributes: dict[str, str] = field(default_factory=dict)
    outlier_counts: dict[str, int | None] = field(default_factory=dict)

    def eligible_values(self, quantity: str, eligible_mask: frozenset[int], eligible_dqf: frozenset[int]) -> list[PixelValue]:
        result: list[PixelValue] = []
        for pixel in self.pixels:
            if pixel.mask not in eligible_mask or pixel.dqf not in eligible_dqf:
                continue
            value = pixel.values.get(quantity)
            if value is not None and value.present and value.decoded is not None:
                result.append(value)
        return result

    def incomplete_population_reason(self, quantity: str, eligible_mask: frozenset[int], eligible_dqf: frozenset[int]) -> str | None:
        usable = len(self.eligible_values(quantity, eligible_mask, eligible_dqf))
        count = self.reported[quantity].count
        if count is not None:
            if count != usable:
                return f"reported count {count} does not match {usable} usable pixels"
            return None
        if any(
            pixel.mask in eligible_mask
            and pixel.dqf in eligible_dqf
            and (pixel.values.get(quantity) is None or not pixel.values[quantity].present)
            for pixel in self.pixels
        ):
            return "reported count is unavailable and an eligible pixel is missing or invalid"
        return None
