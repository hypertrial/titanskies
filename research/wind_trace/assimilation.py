"""Screen imported GSI diagnostics without inferring operational use from receipts."""

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import netCDF4
import numpy as np

from . import store

HOSTS = {"nomads.ncep.noaa.gov", "www.ncei.noaa.gov", "noaa-gfs-bdp-pds.s3.amazonaws.com"}
SOURCES = {
    "global_analysis": "https://www.nco.ncep.noaa.gov/pmb/codes/nwprod/gfs.v16.3.36/parm/config/config.anal",
    "regional_analysis": "https://www.nco.ncep.noaa.gov/pmb/codes/nwprod/rap.v5.1.25/scripts/exrap_analysis.sh",
}
FIELDS = {
    "latitude": ("Latitude", "latitude"),
    "longitude": ("Longitude", "longitude"),
    "pressure": ("Pressure", "pressure"),
    "time": ("Time", "time"),
    "u": ("u_Observation", "u_observation"),
    "v": ("v_Observation", "v_observation"),
    "use": ("Analysis_Use_Flag", "analysis_use_flag"),
    "inverse_error": ("Inverse_Observation_Error", "inverse_observation_error"),
    "observation_type": ("Observation_Type", "observation_type"),
    "satellite": ("Satellite_ID", "satellite_id"),
}


def classify(record: dict) -> str:
    """Only independently validated individual, final-stage evidence can show use."""
    if not record.get("identity_verified") or not record.get("diagnostic_hash_verified"):
        return "unresolved"
    state = record.get("state")
    if state == "excluded_by_design" and record.get("version_verified"):
        return state
    if state in ("rejected", "monitored") and record.get("diagnostic_stage"):
        return state
    if state == "assimilated" and record.get("diagnostic_stage") == "final_analysis":
        weight = record.get("effective_weight")
        if isinstance(weight, (int, float)) and not isinstance(weight, bool) and math.isfinite(weight) and weight > 0:
            return state
    return "unresolved"


def probe(root: Path) -> dict:
    """Download small version-specific published configuration references."""
    records = []
    for key, url in SOURCES.items():
        try:
            path = store.fetch(root, url, root / "references" / (key + ".txt"), 2 * store.MIB, group="metadata")
            records.append({"name": key, "url": url, "sha256": store.sha(path), "status": "available"})
        except (OSError, ValueError) as exc:
            records.append({"name": key, "url": url, "status": "unavailable", "reason": str(exc)[:200]})
    store.save(root / "assimilation" / "references.json", records)
    return {"references": records}


def inspect(path: Path, receipt: dict) -> dict:
    """Screen candidate arrays; an imported receipt is never proof of lineage."""
    with netCDF4.Dataset(path) as dataset:
        attrs = {k: str(getattr(dataset, k))[:200] for k in dataset.ncattrs()}
        found = {name: next((v for v in variants if v in dataset.variables), None) for name, variants in FIELDS.items()}
        shapes = {name: list(dataset.variables[key].shape) for name, key in found.items() if key}
        dimensions = {tuple(shape) for shape in shapes.values()}
        sample = {}
        for name, key in found.items():
            if key and len(dataset.variables[key].shape) == 1:
                values = np.ma.asarray(dataset.variables[key][: min(1024, dataset.variables[key].shape[0])])
                sample[name] = {"units": str(getattr(dataset.variables[key], "units", "")), "valid_in_sample": int(values.count())}
        keys = ("source", "source_observation", "date_time", "cycle", "system", "stage", "version")
        internal = {k: attrs[k] for k in keys if k in attrs}
        variables = sorted(dataset.variables)
    missing = [k for k, v in found.items() if not v]
    return {
        "sha256": receipt["sha256"],
        "system": receipt["system"],
        "day": receipt["day"],
        "hour": receipt["hour"],
        "classification": "unresolved",
        "internal_attributes": internal,
        "variables": variables,
        "fields": found,
        "shapes": shapes,
        "sample": sample,
        "missing_fields": missing,
        "consistent_shapes": len(dimensions) == 1,
        "reason": "Candidate diagnostic requires authenticated operational provenance, documented schema and unique observation links",
    }


def run(root: Path) -> dict:
    records = []
    for receipt_path in sorted((root / "imports").glob("*/receipt.json")):
        try:
            if receipt_path.is_symlink() or receipt_path.parent.is_symlink():
                raise ValueError("Unsafe receipt path")
            receipt = json.loads(receipt_path.read_text())
            if receipt.get("type") != "diag":
                continue
            checksum = receipt["sha256"]
            source = urlsplit(receipt["source_url"])
            payload = receipt_path.parent / "input"
            if (
                not isinstance(checksum, str)
                or not re.fullmatch(r"[0-9a-f]{64}", checksum)
                or receipt_path.parent.name != checksum
                or source.scheme != "https"
                or source.netloc not in HOSTS
                or source.fragment
                or source.username
                or source.password
                or receipt.get("system") not in {"gdas", "gfs", "rap"}
                or not isinstance(receipt.get("hour"), int)
                or isinstance(receipt["hour"], bool)
                or not 0 <= receipt["hour"] < 24
                or payload.is_symlink()
                or not payload.is_file()
            ):
                raise ValueError("Untrusted diagnostic receipt")
            date.fromisoformat(receipt["day"])
            with payload.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != checksum:
                raise ValueError("Diagnostic hash mismatch")
            records.append(inspect(payload, receipt))
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            records.append({"classification": "unresolved", "reason": str(exc)[:200]})
    result = {
        "status": "unavailable" if not records else "unresolved",
        "records": records,
        "reason": "No independently validated operational individual-use evidence",
    }
    store.save(root / "assimilation" / "summary.json", result)
    return result
