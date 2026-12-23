"""Stress-test the December roster library against all 37 earlier positional challenges."""

import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .falsify import digest
from .falsify_proof import checked
from .falsify_reconstruct import TARGET, load, shortest, templates, unique, write
from .falsify_rival import normalized

CHALLENGES = "a733aa088fbe8eee9d90929be90778be3d09e67ef0f2f073e09dfec82ad2281e"
SUMMARY = "9559b755b826629cec784e72cdef01692e39972f86100e8bea9ac82535287bd3"


def address(ids, target=TARGET):
    if ids.count(target) != 1:
        return None
    i = ids.index(target)
    return (i + 1, ids[i // 2], i // 2 + 1, i % 2 + 1)


def calibration(groups, gd):
    counts = Counter()
    for (time, suffix), actual in groups.items():
        if suffix not in ("-", "CCC") or TARGET not in actual:
            continue
        records = gd.get((time, suffix), [])
        if not unique(records):
            counts[suffix + "/no_unique_projection"] += 1
            continue
        best = shortest(templates(groups, time, suffix, [v["sid"] for v in records]))
        if len(best) != 1:
            counts[suffix + "/abstain"] += 1
        else:
            counts[suffix + ("/exact_address" if address(best[0]) == address(actual) else "/different_address")] += 1
    return counts


def run(root, review, out):
    groups, gd = load(root, review)
    base = root / "projections"
    hashes = checked(base / "summary.json", SUMMARY)["sha256"]
    challenges = checked(review / "opposition/challenge_windows.json", CHALLENGES)
    paths = []
    for month in sorted({x["stamp"][:6] for x in challenges}):
        path = base / f"raw-{month}.parquet"
        if digest(path) != hashes[path.name]:
            raise ValueError("projection digest")
        paths.append(str(path))
    data = defaultdict(list)
    with duckdb.connect(config={"threads": 2}) as db:
        cursor = db.execute(
            """select stamp,cycle,seq,bbb,sid,num,t,w,wd,p from read_parquet(?)
            where stamp in (select unnest(?)) and bu='ISAI01' and org='SBBR' order by stamp,cycle,num""",
            [paths, [r["stamp"] for r in challenges]],
        )
        columns = [c[0] for c in cursor.description]
        for row in cursor.fetchall():
            record = dict(zip(columns, row, strict=True))
            data[row[:4]].append(record)
    counts = Counter()
    evidence = []
    proof = ["import CorrectionEvidence", "open CorrectionEvidence"]
    for x in challenges:
        t = x["stamp"]
        target = x["target_record"]
        donor = x["donor_record"]
        suffix = target["bbb"]
        records = data[t, target["cycle"], target["seq"], suffix]
        if len(records) != x["roster"]["size"] or not unique(records):
            raise ValueError("roster")
        for r in [target, donor]:
            (y,) = [item for item in records if item["sid"] == r["sid"]]
            if y["num"] != r["num"] or normalized(y) != r["values"]:
                raise ValueError("record")
        ids = [r["sid"] for r in records]
        choices = templates(groups, t, suffix, ids)
        best = shortest(choices)
        candidates = []
        for roster, support in choices.items():
            pos, sid, origin, occ = address(roster)
            match = sid == donor["sid"] and occ == 1
            candidates.append(
                dict(
                    roster=roster,
                    support=support,
                    position=pos,
                    donor=sid,
                    origin=origin,
                    occurrence=occ,
                    match=match,
                    shortest=roster in best,
                )
            )
            proof.append(f"-- {t} {suffix}")
            proof.append(
                f"example : Source412Evidence.embeds {ids} {list(roster)} = true ∧ "
                f"routed {list(roster)} {TARGET} {donor['sid']} {pos} {origin} = {str(match).lower()} := by decide +kernel"
            )
        hit = any(c["match"] for c in candidates)
        if not best:
            status = "none"
        elif len(best) > 1:
            status = "tie"
        else:
            (picked,) = [c for c in candidates if c["shortest"]]
            if picked["occurrence"] != 1:
                status = "secondary_slot"
            else:
                status = "recovers" if picked["match"] else "different_primary_donor"
                counts["absent_primary_donor"] += picked["donor"] not in ids
        counts[status] += 1
        counts["any"] += hit
        counts["two_station_any"] += hit and len(records) == 2
        evidence.append(dict(stamp=t, suffix=suffix, projected=ids, donor=donor["sid"], candidates=candidates, status=status))
    out.mkdir()
    path = out / "Transfer.lean"
    path.write_text("\n".join(proof) + "\n")
    stats = calibration(groups, gd)
    write(out / "transfer.json", dict(stats=stats, counts=counts, keys=evidence, proof=digest(path), inventory=CHALLENGES))
    print(counts, stats)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
