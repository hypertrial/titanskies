"""Align retained Source 412 values to actual bulletin order, retaining every competing prediction."""

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .sigma_world import verify_cache


def convert(c):
    return tuple(
        None if x is None else (x - offset) * factor for x, offset, factor in zip(c, [27315, 0, 0, 0], [10, 100, 1000, 100], strict=True)
    )


def projections(rows):
    flat = [(j, k, c) for j, r in enumerate(rows) for k, c in enumerate(r[3])]
    for i, (sid, stamp, _, cells) in enumerate(rows):
        j, k, c = flat[i]
        yield i, sid, stamp, j, k, c, cells[0]


def published(x, ed, stamps):
    db = duckdb.connect(config={"threads": 3, "memory_limit": "2GB"})
    paths = []
    for month in sorted({s[:6] for s in stamps}):
        partition = x / f"part{ed}" / f"m={month}"
        files = sorted(str(p) for p in partition.glob("*.parquet"))
        if not files or not db.execute("select 1 from read_parquet(?) where stamp[:6]=? limit 1", [files, month]).fetchone():
            db.close()
            raise ValueError(f"missing release data for {partition}")
        paths.extend(files)
    pub = defaultdict(list)
    if paths:
        for sid, stamp, station, file_no, row_no, name, v, mc, qc in db.execute(
            """
        select native_id[5:]::int, stamp,station,file_no,row_no,variable,
        case when regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?') then
        (try_cast(value_raw as decimal(14,3))*1000)::bigint end, mc,qc
        from read_parquet(?) where stamp in (select unnest(?)) and report='FM94_1'
        and regexp_full_match(native_id,'WMO-[0-9]{5}') and utc[18:19]='00' and utc[12:13]<>'24'
        and variable in ('temperature','wind_speed','wind_direction','station_level_pressure')""",
            [paths, sorted(stamps)],
        ).fetchall():
            pub[sid, stamp].append(((station, file_no, row_no), name, v, mc, qc))
    db.close()
    return pub


def observation(records):
    if not records:
        return "absent", "", None
    if len({r[0] for r in records}) != 1 or len({r[1] for r in records}) != len(records):
        return "ambiguous", "", None
    key = records[0][0]
    data = {name: v if mc is None and qc is None else None for _, name, v, mc, qc in records}
    return "available", key, tuple(data.get(k) for k in ("temperature", "wind_speed", "wind_direction", "station_level_pressure"))


def audit(w, x, out):
    out.mkdir(exist_ok=False)
    frames = {}
    with (out / "inventory.csv").open("x") as f:
        writer = csv.writer(f)
        writer.writerow("container offset header sha n status reason".split())
        for p in sorted((w / "inputs").glob("*.bufr")):
            b = p.read_bytes()
            key = p.stem + "-" + hashlib.sha256(b).hexdigest()
            cache = w / "decoded-v2" / (key + ".jsonl")
            verify_cache(cache)
            with cache.open() as stream:
                for line in stream:
                    r = json.loads(line)
                    sha = r.get("sha")
                    writer.writerow([key, r["offset"], r["header"], sha, r.get("n"), r["status"], r.get("reason")])
                    if "rows" in r:
                        j = r["offset"]
                        if hashlib.sha256(b[j : j + r["size"]]).hexdigest() != sha:
                            raise ValueError("frame changed")
                        frames.setdefault(sha, r)
    stamps = {s for r in frames.values() for _, s, _, _ in r["rows"]}
    variants = defaultdict(set)
    for r in frames.values():
        for _, sid, stamp, j, k, c, _ in projections(r["rows"]):
            variants[sid, stamp].add((r["rows"][j][0], k, tuple(c), r["rows"][j][2] if k else 0))
    with (out / "cases.csv").open("x") as f, (out / "Proof.lean").open("x") as proof:
        print("import WorldSigma\nopen WorldSigma\nset_option maxRecDepth 8192", file=proof)
        writer = csv.writer(f)
        writer.writerow(
            "ed sha header stamp sid country station_key pos donor origin_pos occurrence code uniform variants pred own obs outcome "
            "primary_hits stat_hits pressure_match wind primary_wind_hits statistic_wind_hits".split()
        )
        for ed in ("18", "21"):
            pub = published(x, ed, stamps)
            counts = Counter()
            for sha, r in frames.items():
                rows = r["rows"]
                ids = [a[0] for a in rows]
                freq = Counter(ids)
                uniform = all(len(a[3]) == 2 for a in rows)
                prim = [convert(a[3][0])[:3] for a in rows]
                stats = [convert(a[3][1])[:3] for a in rows if a[2] == 9 and len(a[3]) == 2]
                for i, sid, stamp, j, k, c, local in projections(rows):
                    donor = ids[j]
                    code = rows[j][2] if k else 0
                    pred = convert(c)
                    own = convert(local)
                    nv = len(variants[sid, stamp])
                    status, key, obs = observation(pub.get((sid, stamp)))
                    if not sid or not donor or freq[sid] != 1 or freq[donor] != 1:
                        status = "identity"
                    elif stamp != rows[j][1]:
                        status = "mixed_time"
                    elif status == "available":
                        if nv != 1:
                            status = "conflict"
                        elif None in obs[:3]:
                            status = "incomplete_output"
                        elif None in pred[:3]:
                            status = "incomplete_input"
                        elif pred[:3] == obs[:3]:
                            status = "match"
                        else:
                            status = "different"
                    counts[status] += 1
                    wind = "unresolved"
                    if status in ("match", "different", "incomplete_output", "incomplete_input") and k and code == 9:
                        if None not in (*pred[1:3], *obs[1:3]):
                            wind = "match" if pred[1:3] == obs[1:3] else "different"
                    if wind == "match":
                        widths = [len(a[3]) for a in rows]
                        args = " ".join(map(str, (i + 1, sid, j, donor, code, *c[1:3], *obs[1:3])))
                        print(f"-- {ed} {sha} {stamp} {sid}\nexample : WindValid {ids} {widths} {args} := by decide +kernel", file=proof)
                    complete = obs and None not in obs[:3]
                    writer.writerow(
                        [
                            ed,
                            sha,
                            r["header"],
                            stamp,
                            sid,
                            key[0][:2] if key else "",
                            key,
                            i + 1,
                            donor,
                            j + 1,
                            k + 1,
                            code,
                            uniform,
                            nv,
                            pred,
                            own,
                            obs,
                            status,
                            prim.count(obs[:3]) if complete else None,
                            stats.count(obs[:3]) if complete else None,
                            obs[3] == pred[3] if obs and obs[3] is not None and pred[3] is not None else None,
                            wind,
                            sum(p[1:] == obs[1:3] for p in prim) if wind == "match" else None,
                            sum(p[1:] == obs[1:3] for p in stats) if wind == "match" else None,
                        ]
                    )
                    if status == "match" and uniform and (not k or code == 9):
                        args = " ".join(f"({v})" for v in (i + 1, sid, donor, code, *c[:3], *obs[:3]))
                        print(f"-- {ed} {sha} {stamp} {sid}\nexample : row {ids} {args} = true := by decide +kernel", file=proof)
            print(ed, counts)


if __name__ == "__main__":
    audit(*map(Path, sys.argv[1:]))
