"""Descriptive, all-four-field scoring. No descriptive run grants confirmatory credit."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .sigma_blind import MODELS, canonical, digest, load_publications, observation
from .trace_compare import VARS

CORE = tuple(VARS[:4])


def joint(rows, publications):
    by_key = defaultdict(dict)
    singleton = set()
    for r in rows:
        key = r["stamp"], r["sid"]
        if r.get("singleton_overlap"):
            singleton.add(key)
        if r["variable"] in by_key[key]:
            raise ValueError("duplicate forecast slot")
        by_key[key][r["variable"]] = r["variants"]
    if not by_key:
        raise ValueError("empty forecast")
    totals = Counter()
    details = []
    for key, slots in sorted(by_key.items()):
        entries = publications.get(key, [])
        actual = [observation(entries, key[1], v) for v in CORE]
        outcomes = {}
        if key in singleton:
            reason = "overlapping_singleton"
        elif not all(v in slots for v in CORE):
            reason = "missing_forecast_field"
        elif any(len(slots[v]) != 1 for v in CORE):
            reason = "conflicting_forecast"
        elif any(s not in ("numeric", "missing") for s, _ in actual):
            reason = "unresolved_publication"
        else:
            reason = "scorable"
            for j, model in enumerate(MODELS, 2):
                predicted = [slots[v][0][j] for v in CORE]
                outcomes[model] = predicted == [value for _, value in actual]
                totals[model] += int(outcomes[model])
        totals[reason] += 1
        details.append(dict(stamp=key[0], sid=key[1], reason=reason, observations=actual, exact=outcomes))
    n = len(by_key)
    return dict(
        n=n,
        counts=totals,
        details=details,
        confirmatory_credit=False,
        exact_count_bounds={m: [totals[m], totals[m] + n - totals["scorable"]] for m in MODELS},
    )


def score(commitment, expected_digest, folder, out):
    data = commitment.read_bytes()
    if digest(data) != expected_digest:
        raise ValueError("commitment digest")
    manifest = json.loads(data)
    raw = (commitment.parent / "forecast.json").read_bytes()
    if manifest["format"] != "source412-input-commitment-v1" or digest(raw) != manifest["forecast_sha256"]:
        raise ValueError("forecast digest or format")
    for name in ("falsify_joint.py", "sigma_blind.py", "trace_compare.py"):
        if manifest["code_sha256"][name] != digest(Path(__file__).with_name(name).read_bytes()):
            raise ValueError("scoring code changed")
    forecast = json.loads(raw)
    if forecast["format"] != "source412-joint-pilot-v1" or forecast["source_sha256"] != manifest["ordered_sha256"]:
        raise ValueError("forecast version or source")
    rows = forecast["rows"]
    exclusions = Counter()
    pubs, hashes = load_publications(folder, {(r["stamp"], r["sid"]) for r in rows}, exclusions)
    result = joint(rows, pubs)
    result.update(publications=hashes, excluded_rows=exclusions, manifest=expected_digest)
    with out.open("xb") as f:
        f.write(canonical(result))


if __name__ == "__main__":
    score(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
