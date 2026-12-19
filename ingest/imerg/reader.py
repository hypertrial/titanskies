"""NetCDF4 reader for IMERG granules (`Grid/precipitationCal`).

Mirrors the essentials of the pilot reader (`research/pilot/imerg.py`):

- the field is `precipitationCal` under the `Grid` group (searched
  recursively as a fallback, like the pilot's finder); the current V07
  GES DISC cloud distribution renames the same calibrated field to
  `precipitation` (under `Grid` in half-hourly granules, at the root in
  daily/monthly granules), which is accepted as a fallback name;
- an embedded CF `time` must be present, a single finite non-fill value,
  with a standard/gregorian/proleptic_gregorian/julian calendar and units
  that `netCDF4.num2date` decodes (the pilot additionally matched the
  decoded time against the filename granule interval; here the decoded
  time is returned for the caller to perform that check — with the julian
  calendar the decoded date is a Julian-calendar date, so callers must
  use it for ordering only, never as a Gregorian timestamp);
- precipitation units must be one of the pilot's recognised forms when
  present;
- fill, masked, nonfinite and negative values are missing inputs (the
  pilot's `valid` mask was finite and ``>= 0``), counted here rather than
  silently dropped, and never zero-filled.

Exactness: raw stored values are read before auto-scaling
(`set_auto_maskandscale(False)`); each finite value is converted exactly
via `Fraction(float(np.float32(x)))`, then any `scale_factor`/`add_offset`
attributes are applied as exact fractions (the pilot's HDF5 path).  Fill
values are compared on the raw stored values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np

from ingest.imerg.checker import exact_fraction_from_float32

RECOGNISED_UNITS = frozenset(
    {
        "mm/hr",
        "mm/h",
        "mm hr-1",
        "mm h-1",
        "mm/day",
        "mm/d",
        "mm day-1",
        "mm d-1",
    }
)
ALLOWED_CALENDARS = frozenset({"standard", "gregorian", "proleptic_gregorian", "julian"})


@dataclass(frozen=True)
class ImergField:
    """One granule's `precipitationCal` grid as exact fractions (or ``None``)."""

    rows: tuple[tuple[Fraction | None, ...], ...]
    units: str
    observed_time: datetime
    time_units: str
    calendar: str
    latitudes: tuple[float, ...] = ()
    longitudes: tuple[float, ...] = ()
    field_name: str = "precipitationCal"
    missing_count: int = 0
    negative_count: int = 0

    @property
    def shape(self) -> tuple[int, ...]:
        return tuple(len(row) for row in self.rows)

    def flat_values(self) -> tuple[Fraction | None, ...]:
        return tuple(value for row in self.rows for value in row)


def _find_variable(dataset: Any, group: str, name: str) -> Any:
    """Prefer ``<group>/<name>``; fall back to the pilot's recursive search."""
    preferred = dataset.groups.get(group) if group in dataset.groups else None
    if preferred is not None and name in preferred.variables:
        return preferred.variables[name]

    def visit(node: Any) -> Any:
        if name in node.variables:
            return node.variables[name]
        for child in node.groups.values():
            found = visit(child)
            if found is not None:
                return found
        return None

    return visit(dataset)


def _text_attr(variable: Any, name: str, default: str) -> str:
    value = getattr(variable, name, default)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _read_time(dataset: Any, group: str) -> tuple[datetime, str, str]:
    variable = _find_variable(dataset, group, "time")
    if variable is None:
        raise ValueError("missing embedded CF time variable")
    raw = np.ma.asarray(variable[:]).reshape(-1)
    if raw.size != 1 or np.ma.is_masked(raw[0]):
        raise ValueError("embedded CF time must be a single unmasked value")
    value = float(raw[0])
    units = _text_attr(variable, "units", "")
    calendar = _text_attr(variable, "calendar", "standard")
    if not np.isfinite(value) or calendar not in ALLOWED_CALENDARS:
        raise ValueError(f"invalid embedded CF time (calendar={calendar!r})")
    try:
        decoded = np.asarray(netCDF4.num2date([value], units, calendar=calendar)).item()
    except (ValueError, OverflowError, TypeError) as error:
        raise ValueError(f"undecodable embedded CF time units: {units!r}") from error
    observed = datetime(
        decoded.year,
        decoded.month,
        decoded.day,
        decoded.hour,
        decoded.minute,
        decoded.second,
        decoded.microsecond,
        tzinfo=UTC,
    )
    return observed, units, calendar


def _fill_values(variable: Any) -> tuple[float, ...]:
    fills: list[float] = []
    for attr in ("_FillValue", "missing_value"):
        if attr in variable.ncattrs():
            fills.extend(float(item) for item in np.asarray(variable.getncattr(attr)).reshape(-1).tolist())
    return tuple(fills)


def _exact_attr_fraction(variable: Any, attr: str, default: Fraction) -> Fraction:
    if attr not in variable.ncattrs():
        return default
    raw = float(np.asarray(variable.getncattr(attr)).reshape(-1)[0])
    if not np.isfinite(raw):
        raise ValueError(f"nonfinite {attr} attribute")
    return exact_fraction_from_float32(raw)


def _read_coordinates(dataset: Any, group: str) -> tuple[tuple[float, ...], tuple[float, ...]]:
    lat_var = _find_variable(dataset, group, "lat")
    lon_var = _find_variable(dataset, group, "lon")
    if lat_var is None and lon_var is None:
        return (), ()
    if lat_var is None or lon_var is None:
        raise ValueError("latitude and longitude must appear together")
    try:
        lat = tuple(float(item) for item in np.ma.asarray(lat_var[:]).reshape(-1).tolist())
        lon = tuple(float(item) for item in np.ma.asarray(lon_var[:]).reshape(-1).tolist())
    except (TypeError, ValueError) as error:
        raise ValueError("unreadable latitude/longitude coordinates") from error
    return lat, lon


def read_precipitation_cal(
    path: Path,
    *,
    field: str = "precipitationCal",
    group: str = "Grid",
    stride: int = 1,
) -> ImergField:
    """Read one granule's precipitation grid as exact ``Fraction`` rows.

    With ``stride > 1`` only every stride-th row and column is converted
    (the raw array is sliced before any per-cell work, so conversion of the
    kept cells is identical); returned rows, coordinates, and the
    missing/negative counts then describe the strided subgrid only. The
    default ``stride=1`` reads the full grid.
    """
    if stride < 1:
        raise ValueError(f"stride must be >= 1, got {stride}")
    with netCDF4.Dataset(path) as dataset:
        observed_time, time_units, calendar = _read_time(dataset, group)
        latitudes, longitudes = _read_coordinates(dataset, group)
        variable = None
        found_field = field
        for candidate in dict.fromkeys((field, "precipitationCal", "precipitation")):
            variable = _find_variable(dataset, group, candidate)
            if variable is not None:
                found_field = candidate
                break
        if variable is None:
            raise ValueError(f"{field} field is missing")
        units = _text_attr(variable, "units", "")
        if units.strip() and units.strip().lower() not in RECOGNISED_UNITS:
            raise ValueError(f"unrecognized precipitation units: {units!r}")
        fills = _fill_values(variable)
        scale = _exact_attr_fraction(variable, "scale_factor", Fraction(1))
        offset = _exact_attr_fraction(variable, "add_offset", Fraction(0))
        variable.set_auto_maskandscale(False)
        raw = np.ma.asarray(variable[:])
        if raw.ndim == 3:
            if raw.shape[0] != 1:
                raise ValueError(f"expected a single-time {found_field} field, got shape {raw.shape}")
            raw = raw[0]
        elif raw.ndim == 0:
            raw = raw.reshape(1, 1)
        elif raw.ndim == 1:
            raw = raw.reshape(1, -1)
        elif raw.ndim != 2:
            raise ValueError(f"unsupported {found_field} shape {raw.shape}")
        mask = np.ma.getmaskarray(raw)
        if stride > 1:
            raw = raw[::stride, ::stride]
            mask = mask[::stride, ::stride]
            latitudes = latitudes[::stride]
            longitudes = longitudes[::stride]
        rows: list[tuple[Fraction | None, ...]] = []
        missing = 0
        negative = 0
        for row_index in range(raw.shape[0]):
            row: list[Fraction | None] = []
            for col_index in range(raw.shape[1]):
                stored = float(np.asarray(raw[row_index, col_index]).item())
                if bool(mask[row_index, col_index]) or not np.isfinite(stored) or stored in fills:
                    row.append(None)
                    missing += 1
                    continue
                value = exact_fraction_from_float32(stored) * scale + offset
                if value < 0:
                    row.append(None)
                    negative += 1
                else:
                    row.append(value)
            rows.append(tuple(row))
    return ImergField(
        rows=tuple(rows),
        units=units,
        observed_time=observed_time,
        time_units=time_units,
        calendar=calendar,
        latitudes=latitudes,
        longitudes=longitudes,
        field_name=found_field,
        missing_count=missing,
        negative_count=negative,
    )


# Alias: the reader returns a whole granule grid.
read_imerg_grid = read_precipitation_cal
