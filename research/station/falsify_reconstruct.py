"""Reconstruct missing ISAI01 rosters without using GHCNh to choose a template."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .falsify import EXPANDED_SHA, digest, frozen_manifest, observed, published
from .falsify_rival import normalized

PROJECTION = "2302a30fa11114d1ffce54fdc963e98117585d530257e425ca98c9ddc7a54718"
REPLAY = "449d73243f8101e8ce36165fc98ed85f40d140ebff4ddff22d874d0a7fcc2a47"
GAPS = {"202612161300": "CCC", "202612161500": "CCC", "202612161700": "-"}
TARGET = 86971


def embeds(projected, template):
    """Keep projected order. Unidentified GDAS rows impose no identity constraint."""
    it = iter(template)
    return all(x in it for x in projected if x > 0)


def templates(groups, stamp, suffix, projected):
    choices = defaultdict(list)
    if not any(x > 0 for x in projected):
        return {}
    for (time, label), roster in groups.items():
        if label == suffix and time != stamp and embeds(projected, roster):
            choices[roster].append(time)
    return dict(choices)


def shortest(choices):
    size = min(map(len, choices), default=None)
    return [x for x in choices if len(x) == size]


def load(root, review):
    manifest = frozen_manifest(root)
    for name, sha in manifest.items():
        if digest(root / "inputs" / name) != sha:
            raise ValueError("container digest")
    raw, replay = review / "raw.jsonl", review / "replay.jsonl"
    if digest(raw) != EXPANDED_SHA or digest(replay) != REPLAY:
        raise ValueError("unexpected decoding")
    groups = {}
    with raw.open() as a, replay.open() as b:
        for first, second in zip(a, b, strict=True):
            f, check = json.loads(first), json.loads(second)
            if f["sha"] != check["sha"] or check["status"] != "match" or check["rows"] != f["rows"]:
                raise ValueError("decoders disagree")
            h = f["header"].split()
            if h[:2] != ["ISAI01", "SBBR"]:
                continue
            stamp = "202612" + h[2]
            key = stamp, h[3] if len(h) == 4 else "-"
            ids = tuple(r[0] for r in f["rows"])
            if key in groups or len(ids) != len(set(ids)) or any(r[1] != stamp or len(r[3]) != 2 for r in f["rows"]):
                raise ValueError(("nonuniform, duplicate or ambiguous frame", key))
            groups[key] = ids
    path = root / "projections/raw-202612.parquet"
    if digest(path) != PROJECTION:
        raise ValueError("GDAS projection")
    gd = defaultdict(list)
    with duckdb.connect(config={"threads": 2}) as db:
        data = db.execute(
            """select stamp, bbb, cycle, seq, num, sid, t, w, wd, p, ry, rm, rd, hr, mi
            from read_parquet(?) where stamp >= '202612150000' and bu='ISAI01' and org='SBBR'
            order by stamp, bbb, cycle, num""",
            [str(path)],
        )
        cols = [c[0] for c in data.description]
        for values in data.fetchall():
            x = dict(zip(cols, values, strict=True))
            x["quartet"] = normalized(x)
            gd[x["stamp"], x["bbb"]].append(x)
    return groups, gd


def unique(group):
    ids = [r["sid"] for r in group if r["sid"] > 0]
    return len({(r["cycle"], r["seq"]) for r in group}) == 1 and len(ids) == len(set(ids)) and len({r["num"] for r in group}) == len(group)


def forecast(roster, records):
    if not unique(records):
        raise ValueError("ambiguous GDAS sequence")
    by_id = {r["sid"]: r for r in records if r["sid"] > 0}
    for i, sid in enumerate(roster):
        if not sid or i % 2:
            continue
        donor = roster[i // 2]
        row = by_id.get(donor)
        yield dict(
            sid=sid,
            position=i + 1,
            donor=donor,
            origin=i // 2 + 1,
            values=row["quartet"] if row else None,
            record=row["num"] if row else None,
        )


def mask(groups, gd):
    """Leave every observed time out of the donor library in turn, including repeats."""
    rows = []
    for (t, label), actual in sorted(groups.items()):
        records = gd.get((t, label), [])
        options = {}
        if not records:
            status = "missing_projection"
        elif not unique(records):
            status = "ambiguous_projection"
        else:
            options = templates(groups, t, label, [r["sid"] for r in records])
            best = shortest(options)
            if len(best) != 1:
                status = "tie" if best else "no_template"
            else:
                status = "exact" if actual == best[0] else "different"
        rows.append(dict(stamp=t, suffix=label, n=len(actual), projected=len(records), templates=len(options), status=status))
    return rows


def reconstruct(groups, gd):
    predictions = []
    for stamp, wanted in GAPS.items():
        if (stamp, wanted) in groups:
            raise ValueError("expected missing frame")
        for (t, suffix), records in sorted(gd.items()):
            if t != stamp:
                continue
            ids = [r["sid"] for r in records]
            choices = templates(groups, t, suffix, ids) if unique(records) else {}
            best = shortest(choices)
            options = [
                dict(roster=ids_, support=times, selected=len(best) == 1 and ids_ == best[0], predictions=list(forecast(ids_, records)))
                for ids_, times in choices.items()
            ]
            predictions.append(
                dict(stamp=t, suffix=suffix, projected=ids, unique_group=unique(records), challenge=suffix == wanted, options=options)
            )
    if sum(x["challenge"] for x in predictions) != 3:
        raise ValueError("missing challenge")
    return predictions


def score(predictions, pubs):
    counts = Counter()
    details = []
    for group in predictions:
        for option in group["options"]:
            if not group["challenge"] or not option["selected"]:
                continue
            for pred in option["predictions"]:
                key = (pred["sid"], group["stamp"])
                state, obs = observed(pubs.get(key))
                v = pred["values"]
                if state == "available":
                    state = (
                        "incomplete_output"
                        if None in obs
                        else "incomplete_projection"
                        if v is None or None in v
                        else "exact"
                        if list(obs) == v
                        else "different"
                    )
                counts[group["stamp"] + "/" + state] += 1
                details.append(dict(**pred, stamp=key[1], status=state, obs=obs))
    return counts, details


def write(path, value):
    with path.open("x") as f:
        json.dump(value, f, sort_keys=True, separators=(",", ":"))
        f.write("\n")


def run(root, review, release, out):
    groups, gd = load(root, review)
    masked = mask(groups, gd)
    predictions = reconstruct(groups, gd)
    out.mkdir()
    write(out / "masked.json", masked)
    write(out / "predictions.json", predictions)
    report = dict(
        projection=PROJECTION,
        raw=EXPANDED_SHA,
        replay=REPLAY,
        source=digest(Path(__file__)),
        predictions=digest(out / "predictions.json"),
        masked=digest(out / "masked.json"),
        statuses=Counter(r["status"] for r in masked),
        duckdb=duckdb.__version__,
    )
    for ed in ("18", "21"):
        pubs, _ = published(release, ed, set(GAPS))
        counts, details = score(predictions, pubs)
        write(out / (ed + ".json"), details)
        report[ed] = dict(counts=counts, sha=digest(out / (ed + ".json")), publication=digest(release / (ed + ".psv")))
    write(out / "report.json", report)
    print(report)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
