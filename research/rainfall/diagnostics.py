"""Keep deployment effects, matched map differences and operational attribution separate."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from . import store, study


def evaluate(root: Path, rows: list[dict], pairs: list[dict]) -> dict:
    archive = [x for x in rows if x["product"] == study.L and x["agreement"]]
    historical = {}
    daily: dict = {}
    transitions: dict = {}
    maps: dict = {}
    with store.db(root) as c:
        ground_urls = {x[0] for x in c.execute("select url from slots where phase='storm' and url is not null")}
        last = dict(c.execute("select sat,max(start) from sources where product='legacy' and sat in ('G18','G19') group by sat"))
    for sat, cut in study.CUTS.items():
        series = [x for x in archive if x["sat"] == sat]
        screened = [x for x in series if x["phase"] in ("screen", "confirmation")]
        daily[sat] = {}
        for phase in ("screen", "confirmation"):
            sampled = [x for x in screened if x["phase"] == phase and x["url"] not in ground_urls and not x["seen"]]
            daily[sat][phase] = dict(
                scans=len(sampled),
                latest=max((x["start"] for x in sampled), default=None),
                all_closest=sum(x["closest"] == "all_mean" for x in sampled),
                masked=sum(x["masked"] is True for x in sampled),
                totals=dict(Counter(x["volume_state"] for x in sampled)),
            )
        near = [x for x in series if cut - 14 * study.DAY <= datetime.fromisoformat(x["start"]) < cut + 14 * study.DAY]
        transitions[sat] = {}
        maps[sat] = {}
        for label, begin, stop in (("before", cut - 14 * study.DAY, cut), ("after", cut, cut + 14 * study.DAY)):
            period = [x for x in near if begin <= datetime.fromisoformat(x["start"]) < stop]
            held = [
                x
                for x in period
                if x["phase"] == "holdout"
                and not x["seen"]
                and x["url"] not in ground_urls
                and not datetime.fromisoformat(x["start"]) < cut <= datetime.fromisoformat(x["end"])
            ]
            errors = {}
            for field in ("all_mean", "wet_mean", "threshold_mean"):
                values = [
                    abs(x["mean"] - x["metrics"][field])
                    for x in period
                    if x["metrics"][field] is not None and x["mean"] is not None and x["mean"] >= 0
                ]
                errors[field] = median(values) if values else None
            transitions[sat][label] = dict(
                scans=len(period),
                errors_mm_per_hour=errors,
                strict_holdout=len(held),
                closest=dict(Counter(x["closest"] or "unavailable" for x in held)),
                versions=dict(Counter(x["version"] for x in period)),
            )
            aligned = [
                x
                for x in pairs
                if x["sat"] == sat
                and x["status"] == "complete"
                and begin <= datetime.fromisoformat(x["start"]) < stop
                and abs((datetime.fromisoformat(x["start"]) - cut).total_seconds()) <= 86400
            ]
            maps[sat][label] = dict(
                scans=len(aligned),
                median_absolute_difference_mm_per_hour=median(p["intensity_mm_per_hour"]["mae"] for p in aligned) if aligned else None,
            )
    versions = set(x["version"] for x in archive if x["sat"] in study.CUTS)
    for sat in ("G16", "G17"):
        controls = [x for x in archive if x["sat"] == sat]
        historical[sat] = dict(
            scans=len(controls),
            matching_versions=sum(x["version"] in versions for x in controls),
            versions=dict(Counter(x["version"] for x in controls)),
            closest=dict(Counter(x["closest"] or "unavailable" for x in controls)),
        )
    overlaps = Counter(x["phase"] for x in rows if x["url"] in ground_urls and x["phase"] != "storm")
    return dict(
        daily=daily,
        legacy_versions=historical,
        legacy_last_listed=last,
        rollout=transitions,
        maps_within_24h=maps,
        shared_ground_inputs=dict(overlaps),
        holdout_rule="Also exclude ground overlaps from strict confirmation. Ground selection used radar only.",
        matching="Two products use distinct algorithms. Matched map differences do not establish physical accuracy.",
        event_timing="The installation notice marks an exposure window. A crossing scan cannot identify a processing boundary.",
    )
