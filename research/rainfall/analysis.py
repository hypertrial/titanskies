"""Summaries from the latest revisions, keeping prior and held-out samples distinct."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

import duckdb

from . import evaluate, store, study


def baseline(root: Path) -> dict:
    prior = {x["url"]: x for x in store.load(root / "discovery.json")}
    rows = [x for x in evaluate.records(root, True) if x["url"] in prior]
    failures = []
    counts: Counter[str] = Counter()
    for r in rows:
        expected = prior[r["url"]]
        phase = "before" if datetime.fromisoformat(r["start"]) < study.CUTS[r["sat"]] else "after"
        counts[phase] += 1
        if r["masked"]:
            counts[phase + "_masked"] += 1
        if r["volume_state"] in ("missing", "nonfinite", "unavailable"):
            counts[phase + "_" + r["volume_state"]] += 1
        if (
            r["sha"] != expected["sha"]
            or not r["agreement"]
            or r["mean"] != expected["mean"]
            or not math.isclose(r["metrics"]["all_mean"], expected["all_mean"], abs_tol=1e-9)
        ):
            failures.append(r["url"])
    goals = {"before": 140, "after": 260, "after_masked": 260, "after_missing": 203, "after_nonfinite": 57}
    return {
        "counts": dict(counts),
        "errors": failures,
        "unprocessed": len(prior) - len(rows),
        "reproduced": not failures and counts == goals and len(prior) == 400,
    }


def distribution(rows: list[dict]) -> dict:
    comparable = [x for x in rows if x["agreement"]]

    def middle(seq: list) -> float | None:
        vals = [x for x in seq if x is not None]
        return median(vals) if vals else None

    return dict(
        scans=len(rows),
        agree=len(comparable),
        reconciled=sum(bool(r["reconciled"]) for r in comparable),
        masked=sum(bool(r["masked"]) for r in comparable),
        closest=dict(Counter(x["closest"] or "unavailable" for x in comparable)),
        reported_median=middle([x["mean"] for x in comparable if x["mean"] is not None and x["mean"] >= 0]),
        wet_median=middle([x["metrics"]["wet_mean"] for x in comparable]),
        all_median=middle([x["metrics"]["all_mean"] for x in comparable]),
        total=dict(Counter(r["volume_state"] or "absent" for r in comparable)),
        fields={
            k: dict(Counter(f["status"] for x in comparable for f in x["fields"] if f["name"] == k))
            for k in sorted({f["name"] for x in comparable for f in x["fields"]})
        },
    )


def census(rows: list[dict]) -> dict:
    out: dict = {}
    for sat, cut in study.CUTS.items():
        chosen = [
            x
            for x in rows
            if x["sat"] == sat
            and x["product"] == study.L
            and cut - 14 * study.DAY <= datetime.fromisoformat(x["start"]) < cut + 14 * study.DAY
        ]
        before = [x for x in chosen if datetime.fromisoformat(x["start"]) < cut]
        after = [x for x in chosen if datetime.fromisoformat(x["start"]) >= cut]

        def report(sub: list[dict], cut: datetime = cut) -> dict:
            unseen = [x for x in sub if not x["seen"] and not datetime.fromisoformat(x["start"]) < cut <= datetime.fromisoformat(x["end"])]
            return dict(
                all=distribution(sub), unseen=distribution(unseen), holdout=distribution([x for x in unseen if x["phase"] == "holdout"])
            )

        contrasts = {}
        for diff in (-28, -7, 0, 7, 28):
            t = cut + diff * study.DAY
            area = [x for x in rows if x["sat"] == sat and x["product"] == study.L and not x["seen"] and x["agreement"]]
            contrasts[str(diff)] = [
                distribution([x for x in area if t + i * study.HOUR <= datetime.fromisoformat(x["start"]) < t + (i + 12) * study.HOUR])[
                    "closest"
                ]
                for i in (-12, 0)
            ]
        out[sat] = dict(
            before=report(before),
            after=report(after),
            controls=contrasts,
            crossing=[x["start"] for x in before if datetime.fromisoformat(x["end"]) >= cut],
            last_wet=max((x["start"] for x in before if x["closest"] == "wet_mean"), default=None),
            first_all=min((x["start"] for x in after if x["closest"] == "all_mean"), default=None),
        )
    return out


def signature(x: dict) -> tuple:
    return (
        x["mean_state"] == "metadata_violation",
        x["volume_state"] if x["volume_state"] in ("missing", "nonfinite", "unavailable") else "numeric",
        x["closest"],
        x["version"],
    )


def changes(rows: list[dict]) -> list[dict]:
    events = []
    for sat in study.CUTS:
        for product in (study.L, study.E):
            screen = sorted(
                (
                    x
                    for x in rows
                    if x["sat"] == sat and x["product"] == product and x["phase"] == "screen" and not x["seen"] and x["agreement"]
                ),
                key=lambda x: x["start"],
            )

            def state(x: dict, product: str = product) -> tuple:
                if product == study.E:
                    return (x["version"],)
                return signature(x)

            for i, x in enumerate(screen[1:], 1):
                prev = screen[i - 1]
                if state(prev) == state(x):
                    continue
                start = datetime.fromisoformat(x["start"])
                persistent = i + 2 < len(screen) and all(
                    state(y) == state(x) and (datetime.fromisoformat(y["start"]).date() - start.date()).days == j
                    for j, y in enumerate(screen[i + 1 : i + 3], 1)
                )
                events.append(
                    dict(
                        sat=sat,
                        product=product,
                        last=prev["start"],
                        first=x["start"],
                        before=list(state(prev)),
                        after=list(state(x)),
                        persistent=persistent,
                    )
                )
    return sorted(events, key=lambda e: e["first"])


def recovery(rows: list[dict]) -> dict:
    out: dict = {}
    for sat in study.CUTS:
        pairs: dict = defaultdict(dict)
        for x in rows:
            if (
                x["product"] == study.L
                and x["sat"] == sat
                and x["phase"] in ("screen", "confirmation")
                and x["agreement"]
                and not x["seen"]
            ):
                pairs[datetime.fromisoformat(x["start"]).date()][x["phase"]] = x
        out[sat] = {}
        for k in ("mean", "total"):
            days = []
            for day, pair in sorted(pairs.items()):
                if len(pair) == 2 and all(
                    (v["closest"] == "wet_mean" and not v["masked"])
                    if k == "mean"
                    else v["volume_state"] not in ("missing", "nonfinite", "unavailable")
                    for v in pair.values()
                ):
                    days.append(day)

            # A later recurrence invalidates any earlier apparent recovery.
            def improved(x: dict, k: str = k) -> bool:
                if k == "mean":
                    return x["closest"] == "wet_mean" and not x["masked"]
                return x["volume_state"] not in ("missing", "nonfinite", "unavailable")

            adverse = [
                datetime.fromisoformat(x["start"]).date()
                for x in rows
                if x["sat"] == sat and x["product"] == study.L and x["agreement"] and not improved(x)
            ]
            out[sat][k] = next(
                (str(day) for day in days if all(day + j * study.DAY in days for j in range(7)) and (not adverse or max(adverse) < day)),
                None,
            )
    return out


def cross_product(root: Path) -> dict:
    folder = root.parent / "rollout-2"
    p = folder / "report/results.parquet"
    if not p.is_file():
        return dict(status="prior study unavailable")
    fire = duckdb.execute(
        """select phase,status,count(distinct sha) from read_parquet(?) where phase in ('before','after')
     and product like 'ABI-L2-FDC%' and quantity='power' and stat='minimum' group by all""",
        parameters=[str(p)],
    ).fetchall()
    temps = duckdb.execute(
        """select satellite,product,split_part(stratum,'|',3),count(*),sum((raw_classification!='valid')::int),
     sum((raw=0)::int) from read_parquet(?) where product in ('ABI-L2-ACHTF','ABI-L2-LSTF') and phase='matched'
     and stat='minimum' group by all order by 1,2,3""",
        parameters=[str(p)],
    ).fetchall()
    expand = []
    for sat in study.CUTS:
        for prod in ("ABI-L2-ACHTF", "ABI-L2-LSTF"):
            prepost = [(a / n, b / n) for s, pd, _, n, a, b in temps if sat == s and prod == pd]
            if len(prepost) == 2 and max(abs(a - b) for a, b in zip(*prepost, strict=True)) >= 0.5:
                expand.append([sat, prod])
    return dict(
        prior_sha=study.sha(p),
        fire={f"{t}_{s}": n for t, s, n in fire},
        temperature=temps,
        expand=expand,
        limitation="Recomputed from prior results. A shared change date cannot identify common code.",
    )


def mechanisms() -> dict:
    cases = {
        "positive": [2.0, 5.0, 8.0],
        "dry": [0.0] * 12 + [2.0, 5.0, 8.0],
        "light": [0.1, 0.7, 1.0, 2.0, 5.0, 8.0],
        "singleton": [8.0],
        "empty": [],
        "clipping": [0.0, 0.0002, 1.0002, 99.9999, 120.0],
        "missing": [-999.0, 5.0],
        "quality": [2.0, 5.0, 8.0],
    }
    results = {}
    for name, values in cases.items():
        good = [x for i, x in enumerate(values) if x != -999 and not (name == "quality" and i == 1)]
        wet = [x for x in good if 0 < x < 100]

        def avg(a: list) -> float | None:
            return sum(a) / len(a) if a else None

        packed = [min(100, round(x / 0.00152602) * 0.00152602) for x in good]
        results[name] = dict(
            guide=avg(wet),
            dry_included=avg(good),
            threshold=avg([x for x in good if x > 1]),
            unfiltered=avg(values),
            initialized_min=min([0.0] + wet),
            denominator_only=sum(wet) / len(good) if good else None,
            after_packing=avg([x for x in packed if 0 < x < 100]),
            partial_blocks=avg([sum(v) / len(v) for v in (good[:1], good[1:]) if v]),
        )
    return dict(
        examples=results,
        interpretation="Predictions only. A zero-initialized minimum alone cannot change a mean. "
        "Dry inclusion and a denominator change can be observationally equivalent. "
        "Stale valid ranges can mask numeric fields without changing maps.",
    )


def timeline(root: Path, rows: list[dict]) -> dict:
    return dict(
        baseline=baseline(root),
        census=census(rows),
        changes=changes(rows),
        recovery=recovery(rows),
        controls=cross_product(root),
        synthetic=mechanisms(),
    )
