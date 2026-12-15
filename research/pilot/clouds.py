"""Cloud mask category checks on independently read source arrays."""

from pathlib import Path

import h5py
import netCDF4
import numpy as np

from .scalars import scalar

NAMES = ("clear", "probably_clear", "probably_cloudy", "cloudy")


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 1:
        raise ValueError("cloud mask requires one file")
    opener = h5py.File if independent else netCDF4.Dataset
    with opener(str(paths[0]), "r") as f:
        data = f["ACM"]
        flags = np.asarray(data.attrs.get("flag_values", [])) if independent else np.asarray(getattr(data, "flag_values", []))
        if not np.array_equal(flags, [0, 1, 2, 3]):
            return [
                dict(
                    rule="cloud.flags",
                    status="inconclusive",
                    reason="Cloud mask flag values do not match the expected definition.",
                    details={},
                )
            ]
        counts = [0] * 4
        unknown = 0
        binary = comparable = 0
        keys = f if independent else f.variables
        for start in range(0, data.shape[0], 256):
            values = np.ma.asarray(data[start : start + 256]).compressed()
            if "BCM" in keys:
                block = np.ma.asarray(data[start : start + 256]).filled(255)
                other = np.ma.asarray(f["BCM"][start : start + 256]).filled(255)
                keep = (block <= 3) & (other <= 1)
                comparable += int(keep.sum())
                expected = block // 2 if independent else (block >= 2)
                binary += int(np.count_nonzero(keep & (other != expected)))
            if independent:
                histogram = np.bincount(values.astype(np.uint8), minlength=256)
                for index in range(4):
                    counts[index] += int(histogram[index])
            else:
                for index in range(4):
                    counts[index] += int(np.count_nonzero(values == index))
            unknown += int(np.count_nonzero(~np.isin(values, [0, 1, 2, 3, 255])))
        results: list[dict] = []
        for index, name in enumerate(NAMES):
            field = "number_of_" + name + "_pixels"
            if field not in (f if independent else f.variables):
                continue
            raw = scalar(f[field], independent)
            if raw is None:
                results.append(
                    dict(rule="cloud.count." + name, status="unavailable", reason="Published count is missing or invalid.", details={})
                )
                continue
            reported = int(raw)
            calculated = counts[index]
            results.append(
                dict(
                    rule="cloud.count." + name,
                    status="consistent" if reported == calculated and not unknown else "exploratory",
                    reason="Category count comparison; population and fill treatment require specification review.",
                    reported=reported,
                    calculated=calculated,
                    units="pixels",
                    details={"unknown_codes": unknown, "reader": "h5py" if independent else "netCDF4"},
                )
            )
        keys = f if independent else f.variables
        denominator = sum(counts)
        for index, name in enumerate(NAMES):
            field = "percent_" + name + "_pixels"
            if field not in keys or denominator == 0:
                continue
            raw = scalar(f[field], independent)
            if raw is None:
                results.append(
                    dict(
                        rule="cloud.proportion." + name,
                        status="unavailable",
                        reason="Published proportion is missing or invalid.",
                        details={},
                    )
                )
                continue
            value = float(raw)
            results.append(
                dict(
                    rule="cloud.proportion." + name,
                    status="consistent" if np.float32(value) == np.float32(counts[index] / denominator) and not unknown else "exploratory",
                    reason="Class share among four classified values, rounded to float32.",
                    reported=value,
                    calculated=counts[index] / denominator,
                    units="fraction",
                    details={"denominator": denominator, "unknown_codes": unknown},
                )
            )
        if "total_number_of_cloud_mask_points" in keys:
            raw = scalar(f["total_number_of_cloud_mask_points"], independent)
            if raw is None:
                results.append(dict(rule="cloud.total", status="unavailable", reason="Published total is missing or invalid.", details={}))
            else:
                total = int(raw)
                results.append(
                    dict(
                        rule="cloud.total",
                        status="consistent" if total == denominator and not unknown else "exploratory",
                        reason="Four-class denominator compared to published points.",
                        reported=total,
                        calculated=denominator,
                        units="pixels",
                    )
                )
        if comparable:
            results.append(
                dict(
                    rule="cloud.binary",
                    status="consistent" if not binary else "exploratory",
                    reason="Binary flag compared with four-class category on common valid pixels.",
                    reported=binary,
                    calculated=0,
                    units="pixels",
                    details={"comparable": comparable},
                )
            )
        return results
