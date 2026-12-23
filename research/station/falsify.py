"""Model-independent inventory and bounded version tests, separate from the legacy join."""

import ast
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from .falsify_release import FIELDS, RELEASES

# Pins for the two independently replayed inventories. The expanded analysis
# requires the second file because it includes single-station corrections.
MULTI_SHA = "410618252828112fd74489fd5c4d23ec42db9da201db9117f4a475cbf8521370"
EXPANDED_SHA = "a4acfbdc29c2fea01a99132a96c4c93e322dff12bcfde3cc964d47802b25f091"
MANIFEST_SHA = "1b050611198ad7d7be676445f76ef2a0c9228a4695120e5dffefdaff7260d5f9"
REPORT_SHA = "3a4978204b8df99d96ac076d296a7734c9202ca20cb575e1516b95c4aa9d33f7"

EMPTY = (None,) * 4
GROUPS = {"triple": (0, 1, 2), "wind": (1, 2), "quartet": (0, 1, 2, 3), **{v: (i,) for i, v in enumerate(FIELDS)}}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def frozen_manifest(root):
    data = (root / "manifest.sha256").read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST_SHA:
        raise ValueError("unexpected frozen manifest")
    manifest = {name: sha for sha, name in (line.split() for line in data.decode().splitlines())}
    if set(manifest) != {p.name for p in (root / "inputs").glob("*.bufr")}:
        raise ValueError("input inventory")
    return manifest


def frozen_report(census):
    data = (census / "report.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != REPORT_SHA:
        raise ValueError("expected the frozen expanded census report")
    return json.loads(data)


def published(root, ed, times):
    path = root / (ed + ".psv")
    receipt = json.loads(path.with_suffix(".json").read_text())
    checksums = {
        "18": "5a59f38925871efed0cd8fa8b4b283d601e2fac523f1ac18d0351f710411e790",
        "21": "54c124bd54cbed43bd3c6858a8d9b193e5aeacfaac3e190665dd06040fcce75f",
    }
    if receipt["output_sha256"] != checksums[ed] or receipt["rows"] != RELEASES[ed][2]:
        raise ValueError("unexpected projection")
    if receipt["archive_sha256"] != RELEASES[ed][1] or digest(path) != receipt["output_sha256"]:
        raise ValueError("unverified release")
    by_key = defaultdict(list)
    counts = Counter()
    with path.open() as stream:
        for line in stream:
            counts["rows"] += 1
            file, line_no, station, utc, tail = line.rstrip("\n").split("|", 4)
            stamp = utc[:10].replace("-", "") + utc[11:16].replace(":", "")
            if stamp not in times or utc[16:] != ":00" or utc[11:13] == "24":
                counts["outside"] += 1
                continue
            fields = tail.split("|")
            if len(fields) != 24:
                raise ValueError("format")
            for j in range(4):
                v, m, q, report, source, native = fields[j * 6 : j * 6 + 6]
                if source != "412":
                    continue
                if report != "FM94_1" or not re.fullmatch(r"WMO-\d{5}", native):
                    counts["other_report_or_id"] += 1
                    continue
                value = None
                reason = "numeric"
                if m or q:
                    reason = "flagged"
                elif re.fullmatch(r"-?\d+(?:\.\d{1,3})?", v):
                    value = int(Decimal(v) * 1000)
                else:
                    reason = "invalid" if v else "blank"
                counts[reason] += 1
                by_key[int(native[4:]), stamp].append(((station, int(file), int(line_no) + 1), j, value, reason))
    if counts["rows"] != receipt["selected"]:
        raise ValueError("receipt count")
    return by_key, counts


def observed(records):
    if not records:
        return "absent", EMPTY
    if len({r[0] for r in records}) != 1 or len({r[1] for r in records}) != len(records):
        return "ambiguous", EMPTY
    result = list(EMPTY)
    for _, j, v, _ in records:
        result[j] = v
    return "available", tuple(result)


def scale(cell):
    return tuple(None if n is None else (n - base) * mul for n, base, mul in zip(cell, (27315, 0, 0, 0), (10, 100, 1000, 100), strict=True))


def variants(frame):
    rows = frame["rows"]
    values = [[scale(c) for c in r[3]] for r in rows]
    flat = [(j, k, v) for j, group in enumerate(values) for k, v in enumerate(group)]
    ordered = [v for j in sorted(range(len(rows)), key=lambda i: rows[i][0]) for v in values[j]]
    compact = [v for _, _, v in flat if None not in v[:3]]
    cols = [[v[j] for _, _, v in flat if v[j] is not None] for j in range(4)]
    freq = Counter(r[0] for r in rows)
    primary = Counter(v[0][1:3] for v in values)
    for i, (sid, stamp, _, _) in enumerate(rows):
        j, k, val = flat[i]
        a, b = divmod(i, 2)
        pred = dict(
            flat=val,
            own=values[i][0],
            primary_only=values[i][0],
            sorted_flat=ordered[i],
            fixed2=values[a][b] if b < len(values[a]) else EMPTY,
            adjacent=values[i - 1][0] if i else EMPTY,
            compact_complete=compact[i] if i < len(compact) else EMPTY,
            compact_field=tuple(c[i] if i < len(c) else None for c in cols),
            previous_flat=flat[i - 1][2] if i else EMPTY,
            next_flat=flat[i + 1][2] if i + 1 < len(flat) else EMPTY,
        )
        donor = rows[j]
        yield (
            (sid, stamp),
            dict(
                sha=frame["sha"],
                header=frame["header"],
                pos=i + 1,
                n=len(rows),
                donor=donor[0],
                origin=j + 1,
                occ=k + 1,
                code=donor[2] if k else 0,
                pred=pred,
                primary_ties=primary[val[1:3]],
                bad_target=not sid or freq[sid] != 1,
                bad_donor=not donor[0] or freq[donor[0]] != 1,
                mixed=stamp != donor[1],
            ),
        )


def consensus(values):
    return tuple(next(iter(s)) if len(s) == 1 else None for s in map(set, zip(*values, strict=True)))


def merge(group, model):
    """Apply one suffix rule. A tied conflict blocks the field, including lower ranks."""
    by_rank = defaultdict(list)
    families = set()
    for r in group:
        h = r["header"].split()
        if len(h) not in (3, 4) or (len(h) == 4 and not re.fullmatch("CC[A-Z]", h[3])):
            return EMPTY
        families.add(tuple(h[:3]))
        by_rank[h[3] if len(h) == 4 else ""].append(r["pred"][model])
    if len(families) != 1:
        return EMPTY
    out = list(EMPTY)
    for i in range(4):
        for rank in sorted(by_rank, reverse=True):
            vs = {v[i] for v in by_rank[rank]}
            if vs != {None}:
                if len(vs) == 1:
                    out[i] = vs.pop()
                break
    return tuple(out)


def classify(v, obs, idx):
    if any(obs[j] is None for j in idx):
        return "incomplete_output"
    if any(v[j] is None for j in idx):
        return "unavailable"
    return "match" if all(v[j] == obs[j] for j in idx) else "different"


def legacy_check(path, groups, pubs, out):
    old = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            key = row["ed"], row["sha"], int(row["pos"])
            if key in old:
                raise ValueError("duplicate legacy case")
            old[key] = row
    result = Counter()
    with (out / "reconciliation.csv").open("x") as stream:
        writer = csv.writer(stream)
        writer.writerow(["edition", "sha", "pos", "previous", "independent_frame", "neutral_target"])
        for key, all_rows in groups.items():
            group = [r for r in all_rows if r["n"] > 1 and ("21", r["sha"], r["pos"]) in old]
            nv = len({(r["donor"], r["occ"], r["pred"]["flat"], r["code"]) for r in group})
            for ed, pub in pubs.items():
                status, obs = observed(pub.get(key))
                for r in group:
                    row = old.pop((ed, r["sha"], r["pos"]))
                    v = r["pred"]["flat"]
                    if (
                        (int(row["sid"]), row["stamp"]) != key
                        or row["header"] != r["header"]
                        or ast.literal_eval(row["pred"]) != v
                        or ast.literal_eval(row["obs"] or "None") != (obs if status == "available" else None)
                    ):
                        raise ValueError(("input disagreement", row, r))
                    outcome = "identity" if r["bad_target"] or r["bad_donor"] else "mixed_time" if r["mixed"] else status
                    frame = classify(v, obs, (0, 1, 2)) if status == "available" else status
                    if outcome == "available":
                        outcome = "conflict" if nv != 1 else "incomplete_input" if frame == "unavailable" else frame
                    if outcome != row["outcome"]:
                        raise ValueError(("status disagreement", row, outcome))
                    target = "identity" if r["bad_target"] else status
                    result[f"{outcome}/{frame}/{target}"] += 1
                    writer.writerow([ed, r["sha"], r["pos"], outcome, frame, target])
    if old or sum(result.values()) != 128098:
        raise ValueError(("incomplete census", len(old)))
    return result


def score(groups, pub, ed, out):
    summary = Counter()
    valid = {k: ([] if any(r["bad_target"] for r in rows) else rows) for k, rows in groups.items() if k[0]}
    summary["publication_keys"] = len(pub)
    summary["publication_only"] = len(pub.keys() - valid.keys())
    summary["input_keys"] = len(valid)
    summary["anonymous_rows"] = sum(len(g) for k, g in groups.items() if not k[0])
    summary["duplicate_target_rows"] = sum(r["bad_target"] for k, g in groups.items() if k[0] for r in g)
    with (out / (ed + ".jsonl")).open("x") as log:
        for (sid, t), rows in sorted(valid.items()):
            status, obs = observed(pub.get((sid, t)))
            if not rows:
                summary["ambiguous_target"] += 1
                summary["ambiguous_target/" + status] += 1
                continue
            summary["join/" + status] += 1
            preds = {m: consensus([r["pred"][m] for r in rows]) for m in rows[0]["pred"]}
            for m in ["own", "flat"]:
                preds["merge_" + m] = merge(rows, m)
            for lag in (-1, 1):
                time = (datetime.strptime(t, "%Y%m%d%H%M") + timedelta(hours=lag)).strftime("%Y%m%d%H%M")
                nearby = valid.get((sid, time))
                preds["lag" + str(lag)] = consensus([r["pred"]["own"] for r in nearby]) if nearby else EMPTY
            reasons = [status if status != "available" else "no_source_field"] * 4
            if status == "available":
                for _, j, _, reason in pub[sid, t]:
                    reasons[j] = reason
            for m, vs in preds.items():
                for j, name in enumerate(FIELDS):
                    available = "missing" if vs[j] is None else "numeric"
                    summary[f"coverage/{m}/{name}/{available}/{reasons[j]}"] += 1
            if status != "available":
                continue
            verdict = {}
            for m, v in preds.items():
                for label, idx in GROUPS.items():
                    state = classify(v, obs, idx)
                    summary[f"{m}/{label}/{state}"] += 1
                    if label == "triple":
                        verdict[m] = state
            for m, v in preds.items():
                if verdict[m] in ("match", "different") and verdict["flat"] in ("match", "different") and v[:3] != preds["flat"][:3]:
                    summary[
                        f"contest/{m}/" + ("flat" if verdict["flat"] == "match" else "rival" if verdict[m] == "match" else "neither")
                    ] += 1
            for m in ("own", "flat"):
                for label in ("triple", "quartet", "wind"):
                    outcomes = {classify(r["pred"][m], obs, GROUPS[label]) for r in rows}
                    summary[f"any/{m}/{label}/" + ",".join(sorted(outcomes))] += 1
            candidates = [r for r in rows if r["code"] == 9]
            if candidates:
                states = {classify(r["pred"]["flat"], obs, (1, 2)) for r in candidates}
                summary["stat/" + ",".join(sorted(states))] += 1
                if states == {"match"}:
                    summary["stat_primary_tie/" + str(any(r["primary_ties"] for r in candidates))] += 1
                    summary["stat_calm/" + str(obs[1] == 0)] += 1
                    summary["stat_all_versions/" + str(len(candidates) == len(rows))] += 1
                    summary["stat_named/" + classify(preds["own"], obs, (1, 2))] += 1
            if verdict["merge_flat"] != verdict["flat"]:
                summary["change/" + verdict["flat"] + "/" + verdict["merge_flat"]] += 1
            print(
                json.dumps(dict(sid=sid, stamp=t, obs=obs, source=pub[sid, t], predictions=preds, frames=rows), separators=(",", ":")),
                file=log,
            )
    return summary


def run(root, raw, prior, out):
    if digest(prior) != "3e2f4aa9484d50622763903788435aa12d3114ccc6c5f3954e13a3d43b03cd1a":
        raise ValueError("unexpected legacy file")
    if digest(raw) not in {MULTI_SHA, EXPANDED_SHA}:
        raise ValueError("unexpected raw inventory")
    groups = defaultdict(list)
    seen = set()
    for line in raw.read_text().splitlines():
        frame = json.loads(line)
        if frame["sha"] in seen or not frame["rows"]:
            raise ValueError("invalid frame")
        seen.add(frame["sha"])
        for key, r in variants(frame):
            groups[key].append(r)
    times = {t for _, t in groups}
    if not times or any(t[:6] not in ("202611", "202612") for t in times):
        raise ValueError("outside release scan")
    out.mkdir()
    report = dict(raw=digest(raw), legacy=digest(prior), frames=len(seen), positions=sum(map(len, groups.values())), minutes=len(times))
    pubs = {}
    for ed in RELEASES:
        pubs[ed], report["release" + ed] = published(root, ed, times)
        report[ed] = score(groups, pubs[ed], ed, out)
        print(ed, report[ed]["join/available"], flush=True)
    report["census_sha256"] = {ed: digest(out / (ed + ".jsonl")) for ed in RELEASES}
    report["legacy_check"] = legacy_check(prior, groups, pubs, out)
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
