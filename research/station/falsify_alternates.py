"""Exploratory search for direct named-station alternatives outside the locked profiles."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import eccodes as ec

from .falsify import classify, digest, frozen_manifest, frozen_report, scale
from .falsify_bufr import decode, frames
from .falsify_cert import verified_rows


def search(root, raw, census, out):
    report = frozen_report(census)
    if digest(raw) != report["raw"]:
        raise ValueError("input set")
    targets = {(r["sid"], r["stamp"]): r for r in verified_rows(census, report, "21")}
    seen = {f["sha"] for f in map(json.loads, raw.read_text().splitlines())}
    counts = Counter()
    matches = set()
    wind = set()
    out.mkdir()
    with (out / "candidates.jsonl").open("x") as stream:
        for name, sha in frozen_manifest(root).items():
            data = (root / "inputs" / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("digest")
            for offset, h, msg in frames(data):
                if not msg or not h:
                    continue
                key = hashlib.sha256(msg).hexdigest()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    state, rows = decode(msg, True, ordinary=True)
                except (ValueError, ec.CodesInternalError, OverflowError) as err:
                    counts["unsupported " + str(err)] += 1
                    continue
                counts[state] += 1
                for pos, (sid, stamp, _, cells) in enumerate(rows, 1):
                    target = targets.get((sid, stamp))
                    if not target:
                        continue
                    v = scale(cells[0])
                    obs = target["obs"]
                    joint = classify(v, obs, (0, 1, 2, 3))
                    if joint == "match":
                        matches.add((sid, stamp))
                    if classify(v, obs, (1, 2)) == "match" and any(
                        r["code"] == 9 and classify(r["pred"]["flat"], obs, (1, 2)) == "match" for r in target["frames"]
                    ):
                        wind.add((sid, stamp))
                    print(
                        json.dumps(
                            dict(
                                sid=sid,
                                stamp=stamp,
                                header=h,
                                sha=key,
                                file=name,
                                offset=offset,
                                pos=pos,
                                primary=v,
                                observed=obs,
                                quartet=joint,
                            )
                        ),
                        file=stream,
                    )
            print(name, counts["decoded"], len(matches), len(wind), flush=True)
    (out / "summary.json").write_text(json.dumps(dict(counts=counts, exact_keys=sorted(matches), wind_ties=sorted(wind)), indent=2))


if __name__ == "__main__":
    search(*map(Path, sys.argv[1:]))
