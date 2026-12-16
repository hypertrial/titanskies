"""Checkpointed study phases. Confirmation never drives selection or expansion."""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from research.protocol import sha

from . import analysis, compute, evaluate, pairing, quality, store, study

CENSUS = ["discovery", "control", "census", "holdout"]
OTHER = ["historical", "screen", "matched", "transition", "confirmation", "storm", "expansion"]


def stale_selection(root: Path) -> bool:
    selection = root / "expansion.json"
    return selection.exists() and store.load(selection)["policy"] != evaluate.policy()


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
        stale_selection=stale_selection(root),
        phases=phases,
        issues=unresolved,
        finished=finished,
        charged_bytes=costs,
        retained_bytes=store.size(root),
        complete_inventory=bool(phases) and all(p["expected"] == p["processed"] == p["agreed"] for p in phases),
    )


def estimate(root: Path) -> dict:
    with store.db(root) as c:
        requested = [
            dict(x)
            for x in c.execute(
                """
            select s.product,s.phase,count(*) files,sum(s.size) bytes,
            sum(case when a.resident=1 or s.prior_sha is not null or r.url is not null then 0 else s.size end) new_bytes
            from sources s left join assets a using(url)
            left join results r on s.url=r.url and r.policy=? where s.phase!='' group by 1,2 order by 1,2
        """,
                (evaluate.policy(),),
            )
        ]
    return dict(
        files=requested,
        expected_transfer=sum(row["new_bytes"] for row in requested),
        missing=sum(p["expected"] - p["listed"] for p in status(root)["phases"]),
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
        quality.audit(root)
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
            quality.audit(root)
            trim(root)
    return dict(selected=len(todo), finished=finished)


def trim(root: Path, force: bool = False) -> int:
    """Keep all May, historical, case, paired and exemplar originals."""
    if not force and store.STATE.get(root, (0, 0, 0))[1] < 17 * store.GIB:
        return 0
    with store.db(root) as c:
        candidates = c.execute(
            """select a.path,a.size,s.sat,s.product,s.url,result from assets a join sources s using(url)
             join results r on r.url=s.url and a.sha=r.sha and r.policy=?
             where (s.product!='legacy' or exists(select 1 from quality q where q.url=a.url and q.sha=a.sha and q.policy=?))
             and not a.protected and a.resident and s.phase in ('screen','confirmation','expansion','transition')
             and s.url not in (select url from slots where phase='storm' and url is not null) order by start""",
            (evaluate.policy(), quality.policy()),
        ).fetchall()
        # Anomaly windows must survive later cleanup even after map comparison.
        keep = {
            x[0]
            for x in c.execute(
                """
            select neighbor.url from sources s join results r on r.url=s.url
            join sources neighbor on neighbor.sat=s.sat and neighbor.product in ('legacy','enterprise')
              and neighbor.slot between strftime('%Y-%m-%dT%H:%M:%S+00:00',s.slot,'-10 minutes')
                                   and strftime('%Y-%m-%dT%H:%M:%S+00:00',s.slot,'+10 minutes')
            where r.policy=? and s.product='legacy' and json_extract(r.result,'$.reconciled')=0
        """,
                (evaluate.policy(),),
            )
        }
    version = compute.fingerprint("maps", "pairing")
    pending = {item["url"] for a, b, *_ in pairing.planned(root) if not pairing.pair_path(root, version, a, b).exists() for item in (a, b)}
    removed = 0
    seen = set()
    for row in candidates:
        if row["url"] in pending or row["url"] in keep:
            continue
        answer = json.loads(row["result"])
        if not answer["agreement"] or not answer["reconciled"] or any("contradiction" in f["status"] for f in answer["fields"]):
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
    selection = root / "followup.json"
    if selection.exists():
        saved = store.load(selection)
        if saved["policy"] != evaluate.policy() or saved["signals"] != frozen["signals"]:
            raise ValueError("Inconsistent follow-up design")
        requests = [(p, sat, datetime.fromisoformat(t), "expansion") for p, sat, t in saved["requested"]]
        study.choose(root, requests)
        return dict(events=saved["signals"], requested=len(requests), deferred=saved["deferred"])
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
    end = datetime.fromisoformat(store.load(root / "plan.json")["end"])
    targets = {entry for entry in targets if entry[2] < end}
    study.inventory(root, {(p, s, study.midnight(t)) for p, s, t, _ in targets}, 2)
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
    store.seal(
        selection,
        dict(
            policy=frozen["policy"],
            signals=frozen["signals"],
            requested=[[p, s, t.isoformat()] for p, s, t, _ in requested],
            deferred=len(targets) - len(requested),
        ),
    )
    study.choose(root, requested)
    return dict(events=frozen["signals"], requested=len(requested), deferred=len(targets) - len(requested))


def retirement(root: Path) -> None:
    """Preserve the original midnight window and also cover the announced 15 UTC change."""
    end = datetime.fromisoformat(store.load(root / "plan.json")["end"])
    t = datetime(2026, 11, 2, 15, tzinfo=UTC)
    requests = []
    with store.db(root) as c:
        for sat in study.CUTS:
            last = c.execute("select max(slot) from sources where sat=? and product='legacy'", (sat,)).fetchone()[0]
            for at in study.times(t - 12 * study.HOUR, min(t + 12 * study.HOUR, end)):
                requests.append(("enterprise", sat, at, "transition"))
                if last and at <= datetime.fromisoformat(last):
                    requests.append(("legacy", sat, at, "transition"))
    study.choose(root, requests)


def count_followup(root: Path) -> dict:
    """Supplement the frozen screening study without changing its selections or holdouts."""
    target = root / "count-supplement.json"
    rows = [
        x
        for x in evaluate.records(root)
        if x["product"] == study.L and x["phase"] == "screen" and x["agreement"] and not x["reconciled"] and not x["seen"]
    ]
    if not target.exists():
        requests = set()
        end = datetime.fromisoformat(store.load(root / "plan.json")["end"])
        for row in rows:
            t = datetime.fromisoformat(row["slot"])
            for stamp in study.times(t - study.DAY, min(t + study.DAY, end)):
                for product in (study.L, study.E):
                    requests.add((product, row["sat"], stamp.isoformat()))
        with store.db(root) as c:
            charged = c.execute("select coalesce(sum(bytes),0) from transfers where category='expansion'").fetchone()[0]
            remaining = store.LIMITS["expansion"] * store.GIB - charged
            # Reserve the main expansion even when resuming before its first download.
            pending = c.execute(
                """select coalesce(sum(s.size),0) from sources s left join results r
                      on s.url=r.url and r.policy=? where s.phase='expansion' and r.url is null""",
                (evaluate.policy(),),
            ).fetchone()[0]
            extra = 0
            for k in requests:
                extra += c.execute(
                    """select coalesce(sum(size),0) from sources where product=? and sat=? and slot=?
                                     and phase=''""",
                    k,
                ).fetchone()[0]
        store.seal(
            target,
            dict(
                policy=evaluate.policy(),
                classification="Exploratory count follow-up added after initial screening",
                triggers=[x["url"] for x in rows],
                requested=[list(x) for x in sorted(requests)] if extra + pending <= remaining else [],
                estimate=extra,
                deferred=len(requests) if extra + pending > remaining else 0,
            ),
        )
    frozen = store.load(target)
    if frozen["policy"] != evaluate.policy() or frozen["triggers"] != [x["url"] for x in rows]:
        raise ValueError("Count follow-up changed")
    for x in rows:
        try:
            study.acquire(root, x, protect=True)
            store.issue(root, "count/" + x["url"])
        except OSError as exc:
            store.issue(root, "count/" + x["url"], exc)
    study.choose(root, [(p, s, datetime.fromisoformat(t), "expansion") for p, s, t in frozen["requested"]])
    return dict(scans=len(rows), slots=len(frozen["requested"]), deferred=frozen["deferred"])
