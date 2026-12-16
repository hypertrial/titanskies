"""Reconcile the legacy quality attributes separately from rate and count results."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from research.protocol import digest, sha

from . import compute, evaluate, replay, store, study


def policy() -> str:
    return digest([evaluate.policy(), compute.fingerprint("replay", "quality")])


def audit(root: Path) -> int:
    rev, readers = policy(), compute.readers()
    with store.db(root) as c:
        todo = list(
            c.execute(
                """
            select s.url,r.sha,r.result,s.prior_sha,a.path from results r join sources s using(url)
            left join assets a using(url) left join quality q on r.url=q.url and q.policy=? and r.sha=q.sha
            where product='legacy' and r.policy=? and q.url is null
        """,
                (rev, evaluate.policy()),
            )
        )
    n = 0
    for x in todo:
        h = x["sha"]
        try:
            path = study.original(root, h)
            if not x["prior_sha"] or not path.is_file():
                path = store.checked(root, root / x["path"])
            if sha(path) != h:
                raise ValueError("Legacy quality source changed")
            data = compute.unpack(compute.checkpoint(root, h, readers))
            if (data["sha"], data["url"], data["readers"]) != (h, x["url"], readers):
                raise ValueError("Legacy quality checkpoint mismatch")
            result = replay.flag_check(path, data["second"]["quality_counts"], json.loads(x["result"])["quality_percentages"])
            body = json.dumps(result, sort_keys=True, separators=(",", ":"))
            seal = digest([x["url"], rev, h, body])
            with store.db(root) as c:
                c.execute("insert or ignore into quality values(?,?,?,?,?)", (x["url"], rev, h, body, seal))
                c.execute("delete from issues where id=?", ("flags/" + x["url"],))
            n += 1
        except (OSError, ValueError, KeyError) as exc:
            store.issue(root, "flags/" + x["url"], exc)
    return n


def load(root: Path) -> dict:
    rev = policy()
    out = {}
    with store.db(root) as c:
        for url, h, body, seal in c.execute("select url,sha,result,seal from quality where policy=?", (rev,)):
            if digest([url, rev, h, body]) != seal:
                raise ValueError("Changed quality record")
            out[h] = json.loads(body)
    return out


def summarize(rows: list[dict], verified: dict) -> dict:
    groups: dict = defaultdict(list)
    for x in rows:
        if x["product"] != study.L:
            continue
        sat = x["sat"]
        era = "control"
        if sat in study.CUTS:
            era = "before" if datetime.fromisoformat(x["start"]) < study.CUTS[sat] else "after"
        groups[sat + "/" + era].append(x)
    out = {}
    for group, items in groups.items():
        valid = [x for x in items if x["sha"] in verified and x["agreement"]]
        keys = ("percent_bad_quality_qf", "percent_good_quality_qf")
        measured = [x["quality_percentages"] for x in valid if all(k in x["quality_percentages"] for k in keys)]
        out[group] = dict(
            scans=len(items),
            independent=len(valid),
            comparable=len(measured),
            good_bad_over_one=sum(sum(x[k]["raw"] for k in keys) > 1.000001 for x in measured),
            positive_for_absent_flag=sum(any(f["raw"] > 0 and f["fraction"] == 0 for f in x.values()) for x in measured),
        )
    return out
