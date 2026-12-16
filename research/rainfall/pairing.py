"""Pair selected observations without assigning wrong or unavailable partners."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from research.protocol import digest, sha

from . import compute, maps, store, study


def planned(root: Path) -> list:
    with store.db(root) as c:
        phases: dict = defaultdict(set)
        for sat, slot, phase in c.execute("select sat,slot,phase from slots where url is not null"):
            phases[sat, slot].add(phase)
        rows = c.execute("""select s.*,a.path,coalesce(s.prior_sha,a.sha) as h, a.resident from sources s
            left join assets a using(url) where s.phase!='' and s.sat in ('G18','G19') order by s.created desc,s.url""")
        slots: dict = defaultdict(dict)
        for row in rows:
            slots[row["sat"], row["slot"]].setdefault(row["product"], dict(row))
    strata: dict = defaultdict(list)
    for (sat, slot), pair in slots.items():
        if len(pair) != 2:
            continue
        a, b = pair["legacy"], pair["enterprise"]
        memberships = phases[sat, slot] | {a["phase"], b["phase"]}
        kind = (
            "event"
            if "storm" in memberships
            else "change"
            if {"expansion", "transition"} & memberships
            else "deployment"
            if "matched" in memberships
            else "daily"
        )
        strata[sat, kind, slot[:7]].append((digest([study.SEED, sat, slot]), a, b))
    selected = []
    for (_, kind, _), items in sorted(strata.items()):
        for i, (_, a, b) in enumerate(sorted(items)):
            if kind == "daily" and i % 10 != 0:
                continue
            a.update(pair_kind=kind, double_check=i % 10 == 0)
            selected.append((a, b, kind, i % 10 == 0))
    return selected


def compare_pair(task: tuple) -> dict:
    root, a, b, kind, control, version = task
    paths = []
    for x in (a, b):
        path = study.original(root, x["h"]) if x["prior_sha"] else store.checked(root, root / x["path"])
        if sha(path) != x["h"]:
            raise OSError("Pair identity changed")
        compute.validate(path, x)
        paths.append(path)
    result = maps.compare(paths[0], paths[1], independent=control)
    if result.get("status") == "complete" and not control:
        counts = result["counts"]
        # Repeat anomalous comparisons with an independent decoding path.
        if (
            not counts["common"]
            or (counts["enterprise_only_wet"] + counts["legacy_only_wet"]) > 0.1 * counts["common_valid"]
            or (result["intensity_mm_per_hour"]["mae"] or 0) > 10
        ):
            result = maps.compare(paths[0], paths[1], independent=True)
    return dict(**result, sat=a["sat"], start=a["start"], kind=kind, legacy=a["h"], enterprise=b["h"], policy=version)


def pair_path(root: Path, version: str, a: dict, b: dict) -> Path:
    return store.checked(root, root / "maps" / version / (digest([a["url"], b["url"], a["pair_kind"], a["double_check"]]) + ".json"))


def run(root: Path, workers: int, local: bool = False) -> dict:
    version = compute.fingerprint("maps", "pairing")
    pairs = planned(root)
    pending = [x for x in pairs if not pair_path(root, version, x[0], x[1]).exists()]
    n = 0
    with ProcessPoolExecutor(workers) as pool:
        while pending:
            store.guard(root, 8 * store.MIB)
            count = compute.capacity(root, workers)
            start = pending[:count]
            pending = pending[count:]
            tasks = []
            for a, b, kind, check in start:
                if local and any(not row["prior_sha"] and not row["resident"] for row in (a, b)):
                    continue
                try:
                    for row in (a, b):
                        if not row["prior_sha"] and not row["resident"]:
                            path = study.acquire(root, row)
                            row.update(path=str(path.relative_to(root)), h=sha(path), resident=True)
                    tasks.append(((a, b), pool.submit(compare_pair, (root, a, b, kind, check, version))))
                except OSError as exc:
                    store.issue(root, "pair/" + a["url"], exc)
            for (a, b), future in tasks:
                try:
                    result = future.result()
                    store.seal(pair_path(root, version, a, b), result)
                    store.issue(root, "pair/" + a["url"])
                    n += 1
                except (ValueError, OSError, KeyError) as exc:
                    store.issue(root, "pair/" + a["url"], exc)
    return dict(planned=len(pairs), added=n, pending=len(pairs) - sum(pair_path(root, version, a, b).is_file() for a, b, *_ in pairs))


def records(root: Path) -> list[dict]:
    version = compute.fingerprint("maps", "pairing")
    results = []
    for a, b, kind, _ in planned(root):
        path = pair_path(root, version, a, b)
        if not path.exists():
            continue
        data = store.load(path)
        if (data["legacy"], data["enterprise"], data["policy"], data["kind"]) != (a["h"], b["h"], version, kind):
            raise ValueError("Stale pair summary")
        results.append(data)
    return sorted(results, key=lambda x: x["start"])
