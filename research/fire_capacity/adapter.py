"""Structural coverage contract and primary reader for the synthetic v4 capacity gate."""

from pathlib import Path

from . import blocks
from .frame import canonical, digest, file_digest, validate_week

FIELDS = {
    "published": ("dataset_name", "platform_id", *blocks.SCALARS, "metadata"),
    "plane": ("layer", "sha256", "attrs"),
    "block": ("layer", "y", "x", "height", "width", "dtype", "level", "filters", "payload"),
}


def declarations():
    tables = []
    for name, keys in (("published", []), ("plane", ["layer"]), ("block", ["layer", "y", "x"])):
        fields = []
        for field in FIELDS[name]:
            cell = dict(id=field, meaning=field, kind="text", missing=[""])
            if field.startswith("total_"):
                cell.update(kind="number", unit="positions", whole=True, missing=["", "-1"])
            fields.append(cell)
        table = dict(id=name, key=keys, fields=fields, description=name, role="record" if keys else "reported")
        if keys:
            table["row_unit"] = "pieces"
        tables.append(table)
    claims = [
        dict(
            id="coverage",
            population_id="scans",
            description="Synthetic structural coverage only",
            check="lab",
            fields=[f"{name}.{field}" for name, names in FIELDS.items() for field in names],
        )
    ]
    return tables, claims


def claim_size(unit, source, rows):
    """Match the candidate's held-row accounting, including the reported row twice."""
    held = 0
    for table, names in FIELDS.items():
        extra = 48 + sum(len(canonical(k)) + 1 for k in names)
        for i, row in enumerate(rows[table]):
            if set(row) != set(names):
                raise ValueError("unexpected row fields")
            encoded = canonical([unit, table, source, str(i), [row[k] for k in names]])
            held += (len(encoded) + extra) * (2 if table == "published" else 1)
    if held >= 8 * 2**20:
        raise ValueError("scan exceeds claim limit")
    return held


class Reader:
    """Supply a pinned weekly frame. Gaps are expected units with no rows."""

    def __init__(self, week, expected_sha256):
        if digest(week) != expected_sha256:
            raise ValueError("week identity mismatch")
        self.units = tuple(s["utc"] for s in week["slots"])
        self.sources = {sha: (s["utc"], Path(s["key"]).name) for sha, s in validate_week(week).items()}

    def expected_units(self, contract):
        return (("coverage", unit) for unit in self.units)

    def decode(self, raw_path, contract):
        source = file_digest(raw_path)
        if source not in self.sources:
            raise ValueError("unplanned source")
        unit, name = self.sources[source]
        rows = blocks.read_scan(raw_path)
        if rows["published"][0]["dataset_name"] != name or file_digest(raw_path) != source:
            raise ValueError("source changed or misidentified")
        claim_size(unit, source, rows)
        for table, records in rows.items():
            for i, values in enumerate(records):
                yield dict(unit_ref=unit, table=table, ref=str(i), values=values)
