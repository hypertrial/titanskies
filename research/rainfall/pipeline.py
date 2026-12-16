"""Checkpointed study phases. Confirmation never drives selection or expansion."""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from research.protocol import sha

from . import analysis, compute, evaluate, store, study

CENSUS = ["discovery", "control", "census", "holdout"]
OTHER = ["historical", "screen", "matched", "transition", "confirmation", "storm", "expansion"]


def status(root: Path) -> dict:
    if not (root / "rain.sqlite").is_file():
        return dict(stage="not_started")
    with store.db(root) as c:
        costs = dict(c.execute("select category,sum(bytes) from transfers group by category"))
        phases = [
            dict(x)
            for x in c.execute(
                """select t.product,t.phase,count(*) expected,count(t.url) listed,count(r.url) processed,
            coalesce(sum(json_extract(result,'$.agreement')),0) agreed from slots t left join results r on t.url=r.url
            and r.policy=? group by t.product,t.phase order by 1,2""",
                (evaluate.policy(),),
            )
        ]
        unresolved = c.execute("select count(*) from issues").fetchone()[0]
        finished = c.execute("select count(*) from results where policy=?", (evaluate.policy(),)).fetchone()[0]
    return dict(
        phases=phases,
        issues=unresolved,
        finished=finished,
        charged_bytes=costs,
        retained_bytes=store.size(root),
        complete_inventory=bool(phases) and all(p["expected"] == p["processed"] == p["agreed"] for p in phases),
    )


def selected(root: Path, phases: list[str], product: str | None = None) -> list:
    with store.db(root) as c:
        scored = {x[0] for x in c.execute("select url from results where policy=?", (evaluate.policy(),))}
    return [row for row in compute.jobs(root, phases) if row["url"] not in scored and (not product or row["product"] == product)]


def work(job: tuple) -> tuple:
    root, row, path, h, rev = job
    try:
        if not compute.checkpoint(root, h, rev).exists():
            _, error = compute.decode(job)
            if error:
                return row, None, error
        return evaluate.process((root, row))
    except Exception as exc:
        return row, None, str(exc)


def stage(root: Path, phases: list[str], workers: int, product: str | None = None) -> dict:
    rev, policy = compute.readers(), evaluate.policy()
    todo = selected(root, phases, product)
    finished = 0

    def prepare(row: dict) -> tuple | None:
        try:
            if row["h"] and compute.checkpoint(root, row["h"], rev).exists():
                return root, row, None, row["h"], rev
            path = study.acquire(root, row)
            row["h"] = sha(path)
            return root, row, path, row["h"], rev
        except OSError as error:
            store.issue(root, row["url"], error)
            return None

    if not todo:
        return dict(selected=0, finished=0)
    with ProcessPoolExecutor(workers) as pool, ThreadPoolExecutor(min(workers, 4)) as fetchers:
        for i in range(0, len(todo), 48):
            if evaluate.policy() != policy:
                raise ValueError("Policy changed during run")
            store.guard(root, 128 * store.MIB)
            group = todo[i : i + 48]
            tasks = [fetchers.submit(prepare, r) for r in group]
            while tasks:
                count = compute.capacity(root, workers)
                jobs = [job for f in tasks[:count] if (job := f.result())]
                tasks = tasks[count:]
                for row, result, error in pool.map(work, jobs):
                    if error:
                        store.issue(root, "score/" + row["url"], error)
                    else:
                        evaluate.store_result(root, row, policy, result)
                        store.issue(root, row["url"])
                        store.issue(root, "decode/" + row["url"])
                        finished += 1
            if i % 480 == 0:
                store.write(root / "progress.json", dict(phases=phases, finished=finished, total=len(todo)))
            trim(root)
    return dict(selected=len(todo), finished=finished)


def trim(root: Path, force: bool = False) -> int:
    """Keep all May, historical, case, paired and exemplar originals."""
    if not force and store.STATE.get(root, (0, 0, 0))[1] < 17 * store.GIB:
        return 0
    with store.db(root) as c:
        candidates = c.execute(
            """select a.path,a.size,s.sat,s.product,result from assets a join sources s using(url)
             join results r on r.url=s.url and a.sha=r.sha and r.policy=?
             where not a.protected and a.resident and s.phase in ('screen','confirmation','expansion','transition','matched')
             and not exists(select 1 from slots q where q.url=s.url and q.phase='storm') order by start""",
            (evaluate.policy(),),
        ).fetchall()
    removed = 0
    seen = set()
    for row in candidates:
        answer = json.loads(row["result"])
        if not answer["agreement"] or any("contradiction" in f["status"] for f in answer["fields"]):
            continue
        key = (row["sat"], row["product"], answer["closest"], answer["volume_state"], answer["version"])
        if key not in seen:
            seen.add(key)
            continue
        path = store.checked(root, root / row["path"])
        store.release(root, path)
        removed += row["size"]
        if removed >= store.GIB:
            break
    return removed


def expand(root: Path) -> dict:
    """Freeze detections from screening only before opening withheld observations."""
    target = root / "expansion.json"
    if not target.exists():
        signals = analysis.changes(list(evaluate.records(root)))
        with store.db(root) as c:
            n = c.execute(
                """select count(*) from sources s left join results r on r.url=s.url and r.policy=?
                           where s.phase='screen' and r.url is null""",
                (evaluate.policy(),),
            ).fetchone()[0]
        if n:
            return dict(status="partial", unprocessed=n)
        store.seal(target, dict(signals=signals, policy=evaluate.policy()))
    frozen = store.load(target)
    if frozen["policy"] != evaluate.policy():
        raise ValueError("Changed analysis requires a new expansion policy")
    targets = set()
    for e in frozen["signals"]:
        t = datetime.fromisoformat(e["first"])
        # Include both edges of a possible missing-day transition in the first window.
        for prod in ("legacy", "enterprise"):
            for at in study.times(t - study.DAY, t + study.DAY):
                targets.add((prod, e["sat"], at, "expansion"))
        if e["persistent"]:
            for at in study.times(t - 7 * study.DAY, t + 7 * study.DAY):
                targets.add((e["product"], e["sat"], at, "expansion"))
    # Keep earlier frozen assignments even when windows overlap.
    with store.db(root) as c:
        sizes = {
            (p, s, t): total
            for p, s, t, total in c.execute("""select product,sat,slot,sum(size) from sources
               where phase='' group by product,sat,slot""")
        }
    remaining = store.LIMITS["expansion"] * store.GIB

    def distance(entry: tuple) -> float:
        return min(abs((entry[2] - datetime.fromisoformat(e["first"])).total_seconds()) for e in frozen["signals"] if entry[1] == e["sat"])

    requested = []
    for entry in sorted(targets, key=lambda x: (distance(x), x)):
        p, s, t, _ = entry
        amount = sizes.get((p, s, t.isoformat()), 0)
        if amount <= remaining:
            requested.append(entry)
            remaining -= amount
    study.choose(root, requested)
    return dict(events=frozen["signals"], requested=len(requested), deferred=len(targets) - len(requested))
