"""Observe unfiltered environmental scalars without assuming DQF=0 is their population."""

from __future__ import annotations

from pathlib import Path

import h5py
import netCDF4

from .audit_science import _attrs, _classification, _number, _plain
from .products import product_spec
from .protocol import sha


def audit_environment(path: Path, packet: dict) -> dict:
    if sha(path) != packet["sha256"]:
        raise ValueError("Environmental source hash mismatch")
    meta = packet["metadata"]
    product = meta["product"].removeprefix("ABI-L2-")
    _, quantity, names = product_spec(product)
    groups = {quantity: names}
    if product == "AODF":
        groups = {quantity + "_" + kind: tuple(s + "_aod550_" + kind for s in ("min", "mean", "max")) for kind in ("land", "water")}
    checks = {(c["quantity"], c["stat"]): c for c in packet["checks"]}
    fields = []
    agreement = meta.get("independent_agreement") is True
    counts = {
        "LSTF": "number_good_retrievals",
        "SSTF": "total_number_of_good_quality_ocean_pixels",
        "RRQPEF": "total_pixels_with_successful_retrieval",
    }
    with netCDF4.Dataset(path) as nc, h5py.File(path, "r") as second:
        nc.set_auto_maskandscale(False)
        for q, columns in groups.items():
            spec = dict(zip(("minimum", "mean", "maximum"), columns, strict=True))
            if product in counts:
                spec["count"] = counts[product]
            for stat, name in spec.items():
                c = checks.get((q, stat), {})
                var = nc.variables.get(name)
                attrs = _attrs(var) if var is not None else {}
                scalar = _plain(var[...]) if var is not None else None
                match = name in second and scalar == _plain(second[name][()])
                classification = _classification(scalar, attrs) if var is not None else "absent"
                value = _number(scalar)
                decoded = value * float(attrs.get("scale_factor", 1)) + float(attrs.get("add_offset", 0)) if value is not None else None
                status = "unavailable" if classification != "valid" else "exploratory"
                reason = "Surface population unavailable" if product == "AODF" else "DQF-zero grid, population unresolved"
                if status != "unavailable":
                    if not agreement or not match:
                        status = "inconclusive"
                        reason = "Independent reader disagreement"
                    elif stat == "count" and c.get("status") == "consistent":
                        status = "consistent"
                        reason = "Count agrees with DQF-zero encoded-valid pixels only"
                fields.append(
                    dict(
                        quantity=q,
                        stat=stat,
                        name=name,
                        raw=scalar,
                        decoded=decoded,
                        attrs=attrs,
                        dtype=str(var.dtype) if var is not None else None,
                        raw_classification=classification,
                        status=status,
                        guide_status="unknown",
                        zero_missing_status="unavailable" if value == 0 else status,
                        alternative_status="inconclusive",
                        calculated=c.get("calculated"),
                        count=c.get("count"),
                        reason=reason,
                        reader_agreement=match,
                        anomaly=c.get("anomaly", False),
                    )
                )
            order = checks.get((q, "reported_order"))
            if order:
                fields.append(
                    dict(
                        quantity=q,
                        stat="reported_order",
                        status=order["status"] if agreement else "inconclusive",
                        raw_classification="derived",
                        reason=order["detail"],
                        guide_status="unknown",
                        alternative_status="inconclusive",
                        zero_missing_status="unknown",
                    )
                )
    return {"fields": fields, "reader_agreement": agreement, "diagnostics": packet["checks"]}
