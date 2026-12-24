"""Retrospective adjacent-hour roster and occurrence-width challenges.

The retained inventory is incomplete; absence from it is not evidence of absence
from NOAA's inputs. Values are scaled integers in thousandths, never floats.
"""

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .decision_rules import JOINED, classify
from .falsify import EXPANDED_SHA, digest, scale
from .falsify_reconstruct import REPLAY

CENSUS = "3262395d9ec953d63bc80121f0c2491ba73a5e17d698ba45ec42b812307c12fe"


def vector(v: list[int | None]) -> str:
    return "[" + ",".join("none" if n is None else f"some ({n} : Int)" for n in v) + "]"


def address(rows: list[list[Any]], i: int) -> tuple[int, int, tuple[int | None, ...]]:
    slots = [(row[0], k, scale(cell)) for row in rows for k, cell in enumerate(row[3])]
    return slots[i]


def category(a: list[list[Any]], b: list[list[Any]]) -> str:
    old, new = [r[0] for r in a], [r[0] for r in b]
    common = set(old) & set(new)
    width = any(len(a[old.index(x)][3]) != len(b[new.index(x)][3]) for x in common)
    return ("roster_changed" if old != new else "roster_same") + ("/width_changed" if width else "/width_same")


def experiment(previous: list[list[Any]], current: list[list[Any]], sid: int) -> dict[str, Any]:
    old_ids, ids = [r[0] for r in previous], [r[0] for r in current]
    i = ids.index(sid)
    prior_donor, prior_occ, _ = address(previous, old_ids.index(sid))
    donor, occ, value = address(current, i)
    named = scale(current[i][3][0])
    old = None
    if prior_donor in ids and prior_occ < len(current[ids.index(prior_donor)][3]):
        old = scale(current[ids.index(prior_donor)][3][prior_occ])
    return dict(
        target=sid,
        position=i + 1,
        donor=donor,
        occurrence=occ + 1,
        prior_donor=prior_donor,
        prior_occurrence=prior_occ + 1,
        flat=value,
        prior=old,
        named=named,
    )


def run(review: Path, census: Path, joined: Path, out: Path) -> None:
    for path, pin in (
        (review / "replay.jsonl", REPLAY),
        (review / "raw.jsonl", EXPANDED_SHA),
        (census / "21.jsonl", CENSUS),
        (joined, JOINED["21"]),
    ):
        if digest(path) != pin:
            raise ValueError(f"input digest mismatch: {path}")
    publications = json.loads(joined.read_bytes())
    pubs = {(x["sid"], x["stamp"]): x for x in publications}
    if len(pubs) != len(publications):
        raise ValueError("duplicate joined keys")
    census_rows = [json.loads(x) for x in (census / "21.jsonl").read_text().splitlines()]
    eligible = {(r["sid"], r["stamp"]): r for r in census_rows if r["source"]}
    if set(eligible) != set(pubs):
        raise ValueError("joined keys differ from census")
    grouped = defaultdict(list)
    counts: Counter[str] = Counter()
    raw = (review / "raw.jsonl").read_text().splitlines()
    replay = (review / "replay.jsonl").read_text().splitlines()
    for first, second in zip(raw, replay, strict=True):
        original, f = json.loads(first), json.loads(second)
        if f["status"] != "match" or original["sha"] != f["sha"] or original["rows"] != f["rows"]:
            raise ValueError("independent decoder disagreement")
        h = original["header"].split()
        rows = f["rows"]
        if len(h) not in (3, 4) or not rows:
            counts["frame_without_header"] += 1
            continue
        ids = [r[0] for r in rows]
        times = {r[1] for r in rows}
        if len(times) != 1:
            counts["frame_mixed_time"] += 1
            continue
        stamp = next(iter(times))
        try:
            t = datetime.strptime(stamp, "%Y%m%d%H%M")
        except (ValueError, TypeError):
            counts["frame_invalid_time"] += 1
            continue
        if h[2] != stamp[6:]:
            counts["frame_header_time_mismatch"] += 1
            continue
        f["valid"] = 0 not in ids and len(ids) == len(set(ids)) and all(len(r[3]) in (1, 2) for r in rows)
        if not f["valid"]:
            counts["frame_invalid_identity_or_width"] += 1
        grouped[(h[0], h[1], h[3] if len(h) == 4 else "", t)].append(f)
    records, proofs = [], []
    for (bulletin, origin, suffix, t), current_frames in sorted(grouped.items()):
        prior_frames = grouped.get((bulletin, origin, suffix, t - timedelta(hours=1)), [])
        if not prior_frames:
            continue
        counts["adjacent_group_pairs"] += 1
        if len(current_frames) != 1 or len(prior_frames) != 1:
            counts["ambiguous_frame_pairs"] += 1
            continue
        a, b = prior_frames[0], current_frames[0]
        if not a["valid"] or not b["valid"]:
            counts["invalid_frame_pairs"] += 1
            continue
        ar, br = a["rows"], b["rows"]
        label = category(ar, br)
        counts["pairs/" + label] += 1
        for sid in sorted({r[0] for r in ar} & {r[0] for r in br}):
            counts["targets/" + label] += 1
            key = sid, t.strftime("%Y%m%d%H%M")
            c, p = eligible.get(key), pubs.get(key)
            if c is None:
                counts["excluded/no_publication"] += 1
                continue
            # A competing retained frame can determine the published record.
            if len(c["frames"]) != 1 or c["frames"][0]["sha"] != b["sha"]:
                counts["excluded/multiple_or_other_frames"] += 1
                continue
            if p is None:
                raise ValueError("missing joined provenance")
            fields = [classify(cell, sid) for cell in p["fields"]]
            if any(s[0] != [p["station"], p["file"], p["line"]] for s in c["source"]):
                raise ValueError("publication provenance mismatch")
            if [v if kind == "numeric" else None for kind, v in fields] != c["obs"]:
                raise ValueError("publication value mismatch")
            if any(kind != "numeric" for kind, _ in fields[:3]):
                counts["excluded/non_numeric_source412_triple"] += 1
                continue
            x = experiment(ar, br, sid)
            if x["prior"] is None:
                counts["excluded/prior_occurrence_absent"] += 1
                continue
            if any(v is None for name in ("flat", "prior", "named") for v in x[name][:3]):
                counts["excluded/incomplete_prediction"] += 1
                continue
            obs = c["obs"][:3]
            x.update(
                bulletin=bulletin,
                origin=origin,
                suffix=suffix,
                stamp=key[1],
                previous_sha=a["sha"],
                current_sha=b["sha"],
                category=label,
                observation=obs,
                source=[p["station"], p["file"], p["line"]],
            )
            verdict = "".join("1" if list(x[name][:3]) == obs else "0" for name in ("flat", "prior", "named"))
            changed = (x["donor"], x["occurrence"]) != (x["prior_donor"], x["prior_occurrence"])
            counts[f"scored/{label}/address_{'changed' if changed else 'same'}/{verdict}"] += 1
            records.append(x)
            widths = [len(row[3]) for row in br]
            j = next(j for j in range(len(widths)) if sum(widths[:j]) <= x["position"] - 1 < sum(widths[: j + 1]))
            prior_widths = [len(row[3]) for row in ar]
            prior_position = [row[0] for row in ar].index(sid) + 1
            prior_j = next(k for k in range(len(ar)) if sum(prior_widths[:k]) <= prior_position - 1 < sum(prior_widths[: k + 1]))
            comparisons = " ∧ ".join(
                f"{vector(list(x[name][:3]))} {'=' if bit == '1' else '≠'} {vector(obs)}"
                for name, bit in zip(("flat", "prior", "named"), verdict, strict=True)
            )
            proofs.append(
                f"-- {a['sha']} {b['sha']} target {sid}\n"
                f"example : WorldSigma.start {prior_widths} {prior_j} + {x['prior_occurrence']} = {prior_position} ∧ "
                f"WorldSigma.start {widths} {j} + {x['occurrence']} = {x['position']} ∧ {comparisons} := by decide +kernel"
            )
    out.mkdir(parents=True, exist_ok=False)
    (out / "cases.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    (out / "summary.json").write_text(
        json.dumps(
            dict(counts=counts, scored=len(records), pins=dict(raw=EXPANDED_SHA, replay=REPLAY, census=CENSUS, joined=JOINED["21"])),
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    (out / "Natural.lean").write_text(
        "import Source412Evidence\nset_option maxRecDepth 8192\nset_option maxHeartbeats 4000000\n" + "\n".join(proofs) + "\n"
    )
    print(json.dumps(dict(scored=len(records), counts=counts), sort_keys=True))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
