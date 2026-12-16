"""Check the exact flagged rows separately from wind speed and time."""

from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


def ncep(path: str, targets: dict) -> dict:
    import ncepbufr

    f = ncepbufr.open(path)
    m = 0
    values = {}
    try:
        while f.advance() == 0:
            m += 1
            wanted = targets.get(str(m))
            if not wanted:
                continue
            for j in range(1, max(wanted) + 1):
                if f.load_subset() != 0:
                    raise ValueError("Missing requested subset")
                if j in wanted:
                    temp = f.read_subset("TMDBST").reshape(-1)
                    if len(temp) != 1:
                        raise ValueError("Unsupported temperature profile")
                    values[f"{m}/{j}"] = float(temp[0]) if temp.count() else None
    finally:
        f.close()
    return values


def secondary(path: Path, targets: dict) -> dict:
    from . import independent

    values = {}
    for m, _, n, b, d, k, data in independent.messages(path):
        if str(m) not in targets:
            continue
        reader = independent.Reader(data, n, b, d)
        for key in d[k]:
            if key.startswith("201"):
                reader.extra = int(key[3:]) - 128 if key != "201000" else 0
            elif key.startswith("0"):
                v = reader.field(key, b[key][0] == "TMDBST")
                if v is not None:
                    for j in targets[str(m)]:
                        values[f"{m}/{j}"] = float(v[j - 1]) if math.isfinite(v[j - 1]) else None
                    break
            else:
                break
    return values


def screen(root: Path, summary: dict, jobs: list[dict], approved: dict) -> list[dict]:
    import duckdb

    from . import store

    previous = root.parent / "wind-followup-1" / "flagged.csv"
    if not previous.exists():
        return []
    with previous.open() as f:
        flagged = [
            dict(name=x["name"], sha=x["sha"], index=int(x["index"]), kelvin=float(x["temperature"]))
            for x in csv.DictReader(f)
            if x["temperature_bad"] == "True" and float(x["temperature"]) < 0
        ]
    candidates = defaultdict(list)
    for x in summary.get("results", []):
        if x.get("matched") and x.get("independent_reader_agreed") and x["bufr_sha"] in approved:
            candidates[x["goes_sha"]].append(x)
    rows = []
    by_source = defaultdict(list)
    with duckdb.connect() as db:
        for x in flagged:
            pairs = candidates[x["sha"]]
            linked = False
            for pair in pairs:
                table = root / "matches" / pair["record_file"]
                for msg, sub in db.execute(
                    """select message,subset from read_parquet(?) r where goes_index=?
                    and not exists (select 1 from read_parquet(?) a where a.bufr_sha=?
                    and a.message=r.message and a.subset=r.subset)""",
                    [str(table), x["index"], str(root / "matches/cross-scan-ambiguity.parquet"), pair["bufr_sha"]],
                ).fetchall():
                    rec = dict(x, bufr=pair["bufr_sha"], message=msg, subset=sub, status="unresolved")
                    linked = True
                    rows.append(rec)
                    by_source[pair["bufr_sha"]].append(rec)
            if not linked:
                rows.append(dict(x, status="no linked row"))
    for job in jobs:
        batch = by_source.get(job["sha"])
        if not batch:
            continue
        targets = defaultdict(list)
        for x in batch:
            targets[str(x["message"])].append(x["subset"])
        try:
            proc = subprocess.run(
                [str(root / "tools/ncep/bin/python"), __file__, job["path"], json.dumps(targets)],
                check=True,
                timeout=180,
                text=True,
                capture_output=True,
            )
            first = json.loads(proc.stdout.strip().splitlines()[-1])
            other = secondary(Path(job["path"]), targets)
            for x in batch:
                key = f"{x['message']}/{x['subset']}"
                if key in first and key in other and first[key] == other[key]:
                    x.update(status="missing in BUFR" if first[key] is None else "numeric in BUFR", bufr_kelvin=first[key])
        except (OSError, subprocess.SubprocessError, IndexError, KeyError, ValueError) as exc:
            store.issue(root, "temperature/" + job["sha"], exc)
    return rows


if __name__ == "__main__":
    print(json.dumps(ncep(sys.argv[1], json.loads(sys.argv[2])), allow_nan=False))
