"""Compare retained GDAS positions with the original IS rosters for the same publication keys."""

import ast
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .sigma_compare import convert
from .sigma_world import cache_digest, snapshot_manifest, verify_cache


def subsequence(short, long):
    stream = iter(long)
    return all(x in stream for x in short)


def load(world):
    frames = {}
    manifest = snapshot_manifest(world)
    for name, digest in manifest.items():
        path = world / "inputs" / name
        if cache_digest(path) != digest:
            raise ValueError("input drift")
        cache = world / "decoded-v2" / f"{path.stem}-{digest}.jsonl"
        verify_cache(cache)
        with cache.open() as f:
            for line in f:
                r = json.loads(line)
                if r["status"] == "decoded" and r["header"].startswith("ISAI01 SBBR "):
                    frames[r["sha"], r["header"]] = r["rows"]
    return frames


def compare(world, positions, root, out):
    frames = load(world)
    with duckdb.connect(config={"threads": 2}) as db:
        records = db.execute(
            """select stamp,bbb,cycle,seq,num,sid,t,w,wd,p from read_parquet(?)
            where org='SBBR' and bu='ISAI01' and stamp[:6]='202612' order by num""",
            [str(root / "raw-*.parquet")],
        ).fetchall()
        groups = defaultdict(lambda: defaultdict(list))
        for stamp, suffix, cycle, seq, num, sid, *v in records:
            groups[stamp, suffix][cycle, seq].append((num, sid, v))
        population = db.execute(
            """select count(*) from read_parquet(?)
            where org='SBBR' and bu='ISAI01' and outcome='outside_widths_1_2'""",
            [str(positions / "21-202612.parquet")],
        ).fetchall()[0][0]
        cases = db.execute(
            """select p.stamp,p.sid,p.donor,p.suffix,p.pos,p.j,c.sha,c.header,c.pos::int,
                c.origin_pos::int,c.obs,c.station_key,c.donor::int
            from read_parquet(?) p join read_csv(?,all_varchar=true) c on p.stamp=c.stamp and p.sid=c.sid::int
            where p.org='SBBR' and p.bu='ISAI01' and p.outcome='outside_widths_1_2'
            and c.ed='21' order by p.stamp,p.sid,c.sha""",
            [str(positions / "21-202612.parquet"), str(world / "results/cases.csv")],
        ).fetchall()
    definitions = {}
    proofs = ["import Source412Evidence", "open Source412Evidence", "set_option maxRecDepth 8192", "set_option maxHeartbeats 4000000"]
    counts = Counter()
    keys = defaultdict(set)
    with out.open("x") as f:
        writer = csv.writer(f)
        writer.writerow("stamp sid donor bbb gdas_t gdas_j sha header raw_t raw_j raw_donor status raw_n gdas_n".split())
        for stamp, sid, donor, suffix, t, j, sha, header, rt, rj, obs, key, rd in cases:
            rows = frames.get((sha, header), [])
            ids = [r[0] for r in rows]
            matching = [g for g in groups[stamp, suffix].values() if any(item[1] == sid for item in g)]
            if len(matching) != 1:
                raise ValueError("ambiguous GDAS target")
            group = matching[0]
            gids = [0 if r[1] == -1 else r[1] for r in group]
            if gids[t - 1] != sid or gids[j - 1] != donor or len({r[0] for r in group}) != len(group):
                raise ValueError("projection order")
            if not rows or (header.split()[3:] or ["-"]) != [suffix]:
                status = "other_version"
            elif not key or rd != donor or ids[rt - 1] != sid or ids[rj - 1] != donor or ids.count(sid) != 1 or ids.count(donor) != 1:
                status = "different_identity"
            elif not all(len(r[3]) == 2 and r[1] == stamp for r in rows) or rt != 2 * rj - 1:
                status = "other_layout"
            elif convert(rows[rj - 1][3][0]) != ast.literal_eval(obs) or convert(group[j - 1][2]) != ast.literal_eval(obs):
                status = "different_quartet"
            elif not subsequence(gids, ids):
                status = "not_subsequence"
            else:
                status = "ordered_subset" if len(gids) < len(ids) else "identical"
                pair = (tuple(ids), tuple(gids))
                fresh = pair not in definitions
                idx = definitions.setdefault(pair, len(definitions))
                if fresh:
                    proofs.extend(
                        [
                            f"def raw{idx} : List Nat := {ids}",
                            f"def projected{idx} : List Nat := {gids}",
                            f"example : List.Sublist projected{idx} raw{idx} := embeds_sound _ _ (by decide +kernel)",
                        ]
                    )
                proofs.extend(
                    [
                        f"-- {stamp} {sha}",
                        f"example : restored raw{idx} projected{idx} {t} {j} {rt} {rj} {sid} {donor} = true := by decide +kernel",
                    ]
                )
            keys[stamp, sid].add(status)
            counts[status] += 1
            writer.writerow([stamp, sid, donor, suffix, t, j, sha, header, rt, rj, rd, status, len(rows), len(group)])
    if not definitions:
        raise ValueError("no aligned frames")
    with out.with_suffix(".lean").open("x") as f:
        print("\n".join(proofs), file=f)
    print("December outside-bound keys", population, "overlap", len(keys), "unmatched", population - len(keys))
    print("rows", counts, "keys", Counter(tuple(sorted(v)) for v in keys.values()))


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
