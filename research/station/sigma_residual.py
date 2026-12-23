"""Reproduce the December 21 station 86971 residual study from retained projections."""

import ast
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import duckdb

from .sigma_brazil import DONORS, NAMED, classify

COHORT_SHA256 = "0be71a15a9d750da5f356d149a78f350bfac1ec86af092a72a364700ac7e75a6"


def panel_rows(panel):
    seen = set()
    with panel.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["edition"] != "21" or row["result"] not in {"other", str(NAMED), *map(str, DONORS)}:
                continue
            stamp = row["stamp"]
            obs = ast.literal_eval(row["observed"])
            inputs = ast.literal_eval(row["inputs"])
            if datetime.strptime(stamp, "%Y%m%d%H%M").strftime("%Y%m%d%H%M") != stamp or stamp in seen:
                raise ValueError("invalid or duplicate timestamp")
            seen.add(stamp)
            if set(inputs) != {NAMED, *DONORS} or any(len(v) != 1 for v in inputs.values()):
                raise ValueError("invalid panel candidates")
            for v in [obs, *(values[0] for values in inputs.values())]:
                if not isinstance(v, tuple) or len(v) != 4 or any(type(x) is not int for x in v):
                    raise ValueError("invalid quartet")
            if classify(obs, inputs) != row["result"]:
                raise ValueError("panel label mismatch")
            yield stamp, row["result"], *obs, *inputs[NAMED][0], inputs[DONORS[0]][0], inputs[DONORS[1]][0]


def prepare(db, rows):
    db.execute("""create temp table panel(stamp varchar primary key,label varchar,t int,w int,wd int,p int,
                 ot int,ow int,od int,op int)""")
    db.executemany("insert into panel values(?,?,?,?,?,?,?,?,?,?)", [r[:-2] for r in rows])
    # Search all origins before testing whether the matches belong to the Brazilian family.
    db.execute("""create temp table hits as
        select a.stamp,b.sid,b.org,b.bu,b.cycle,b.seq,b.num,b.bbb from panel a join raw b
        on a.stamp=b.stamp and a.t=(b.t-27315)*10 and a.w=b.w*100 and a.wd=b.wd*1000 and a.p=b.p*100
        where least(b.t,b.w,b.wd,b.p)>=0""")
    if db.execute("""select 1 from hits group by stamp having count(*)<>1 or
        not bool_and(sid>0 and org='SBBR' and bu='ISAI01')""").fetchone():
        raise ValueError("ambiguous or unexpected complete match")
    db.execute("""create temp table br as select stamp,sid,cycle,seq,num,bbb,t,w,wd,p from raw
                  where org='SBBR' and bu='ISAI01'""")
    # Missing identifiers occupy real roster positions, but cannot be selected as donors.
    db.execute("""create temp table ranked as select *,row_number() over(partition by cycle,stamp,seq,bbb order by num) i
        from br where stamp in (select stamp from panel)""")
    if db.execute("""select 1 from ranked group by cycle,stamp,seq,bbb having count(*)<>count(distinct num)
        or count(*)<>count(distinct sid) or count(bbb)<>count(*)""").fetchone():
        raise ValueError("ambiguous roster")
    if db.execute("""select a.stamp from panel a left join ranked r on a.stamp=r.stamp and r.sid=86971
        group by a.stamp having count(r.sid)<>1 or not bool_and((r.t,r.w,r.wd,r.p)=(a.ot,a.ow,a.od,a.op))""").fetchone():
        raise ValueError("named station mismatch")
    expected = {(r[0], sid, *v) for r in rows for sid, v in zip(DONORS, r[-2:], strict=True)}
    actual = set(db.execute("select distinct stamp,sid,t,w,wd,p from ranked where sid in (?,?)", DONORS).fetchall())
    if actual != expected:
        raise ValueError("fixed donor mismatch")
    db.execute("""create temp table evidence as
        with prior as (select h.stamp,h.sid from hits h join ranked t using(stamp)
                       where t.sid=86971 and h.bbb='-' and t.bbb<>'-'),
        history as (select a.*,h.sid last_id,h.stamp last_stamp from panel a
                    asof left join prior h on a.stamp>h.stamp where a.label='other'),
        candidates as (
          select a.*,t.i target,t.bbb target_bbb,t.seq target_seq,t.cycle target_cycle,
                 s.sid,s.t st,s.w sw,s.wd sd,s.p sp,s.i,s.bbb,s.seq,s.cycle,
                 case when h.sid is not null then 4 when s.w>=0 then 3 else 2 end kind
          from history a join ranked t on a.stamp=t.stamp and t.sid=86971
          left join hits h on a.stamp=h.stamp
          join ranked s on a.stamp=s.stamp and s.sid>0 and (
            (h.sid is not null and (s.cycle,s.seq,s.bbb,s.num,s.sid)=(h.cycle,h.seq,h.bbb,h.num,h.sid)) or
            (h.sid is null and a.t=(s.t-27315)*10 and s.wd=-1 and (
              (s.w>=0 and a.w=s.w*100 and a.p=s.p*100) or
              (s.w=-1 and (s.p=-1 or a.p=s.p*100) and (s.cycle,s.seq,s.bbb)=(t.cycle,t.seq,t.bbb) and t.i=2*s.i-1)))))
        select c.*,l.wd current_direction,l.bbb current_bbb from candidates c
        left join ranked l on c.stamp=l.stamp and c.last_id=l.sid""")
    if db.execute("""select a.stamp from panel a left join evidence e using(stamp)
        where a.label='other' group by a.stamp having count(e.sid)<>1""").fetchone():
        raise ValueError("missing or ambiguous residual candidate")


def controls(db):
    return db.execute("""with shifted as (select e.*,offs,
        strftime(strptime(e.stamp,'%Y%m%d%H%M')+offs*interval 1 hour,'%Y%m%d%H%M') alt
        from evidence e cross join (values (-24),(-1),(0),(1),(24)) s(offs))
        select offs,count(distinct a.stamp) filter(b.sid is not null),
        count(distinct a.stamp) filter(a.t=(b.t-27315)*10 and a.w=b.w*100 and a.wd=b.wd*1000 and a.p=b.p*100),
        count(distinct a.stamp) filter(a.kind<4 and a.last_id=b.sid and b.wd>=0),
        count(distinct a.stamp) filter(a.kind<4 and a.last_id=b.sid and a.wd=b.wd*1000)
        from shifted a left join br b on a.alt=b.stamp group by offs order by offs""").fetchall()


def certify(rows, output):
    counts = Counter()
    donors = set()
    with output.open("x") as f:
        print("import WorldSigma\nopen WorldSigma", file=f)
        for r in rows:
            kind = r["kind"]
            obs = [r[k] for k in ("t", "w", "wd", "p")]
            raw = [r[k] for k in ("st", "sw", "sd", "sp")]
            own = [r[k] for k in ("ot", "ow", "od", "op")]
            if any(type(x) is not int for x in [*obs, *raw, *own, r["sid"], kind]):
                raise ValueError("noninteger certificate input")
            same = (r["cycle"], r["seq"], r["bbb"]) == (r["target_cycle"], r["target_seq"], r["target_bbb"])
            positional = same and r["target"] == 2 * r["i"] - 1
            counts[f"kind_{kind}"] += 1
            counts[f"positional_{kind}"] += positional
            counts[f"same_group_{kind}"] += same
            print(f"-- {r['stamp']}\nexample : residual {r['sid']} {obs} {raw} {own} {kind} = true := by decide +kernel", file=f)
            if kind == 4:
                counts["different_suffix_across_groups"] += not same and r["bbb"] != r["target_bbb"]
                donors.add(r["sid"])
                continue
            if not r["last_stamp"] or type(r["current_direction"]) is not int or r["current_direction"] < 0:
                raise ValueError("unavailable direction comparator")
            hit = r["current_direction"] * 1000 == r["wd"]
            counts["direction_matches"] += hit
            print(
                f"example : ({r['last_stamp']} : Nat) < {r['stamp']} ∧ ({r['current_direction']} : Int)*1000 "
                f"{'=' if hit else '≠'} {r['wd']} := by decide +kernel",
                file=f,
            )
    counts["distinct_full_donors"] = len(donors)
    return dict(counts)


def study(x, panel, out):
    paths = [x / f"raw-2026{m:02}.parquet" for m in range(3, 13)]
    data = list(panel_rows(panel))
    if len(data) != 934 or sum(r[1] == "other" for r in data) != 614:
        raise ValueError("expected the frozen December 21 cohort")
    if hashlib.sha256(json.dumps(sorted(data), separators=(",", ":")).encode()).hexdigest() != COHORT_SHA256:
        raise ValueError("unexpected panel content")
    hashes = {}
    for path in [panel, *paths]:
        with path.open("rb") as f:
            hashes[path.name] = hashlib.file_digest(f, "sha256").hexdigest()
    out.mkdir(parents=True, exist_ok=False)
    with duckdb.connect(config={"threads": 3, "memory_limit": "2GB"}) as db:
        db.read_parquet([str(p) for p in paths]).create_view("raw")
        prepare(db, data)
        result = db.execute("select * from evidence order by stamp")
        fields = [c[0] for c in result.description]
        rows = [dict(zip(fields, row, strict=True)) for row in result.fetchall()]
        with (out / "evidence.csv").open("x") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        summary = certify(rows, out / "Residual.lean")
        summary["controls"] = [
            dict(offset_hours=offset, covered=covered, quartet_matches=matches, direction_available=available, direction_matches=hits)
            for offset, covered, matches, available, hits in controls(db)
        ]
    subprocess.run(["lake", "env", "lean", str((out / "Residual.lean").resolve())], cwd="lean", check=True)
    (out / "summary.json").write_text(json.dumps({"sha256": hashes, "results": summary}, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    study(*map(Path, sys.argv[1:]))
