"""Extract reproducible, scaled v2 claims from archived GOES receipts."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np

from ingest.fire.decoder import _classify, _scalar_count, _scalar_reported, _variable_meta
from ingest.fire.lean import build_lean_line
from ingest.fire.policies import load_contract
from ingest.fire.validation import stat_tolerance

CONTRACT = load_contract()


def extract(ds):
    ds.set_auto_maskandscale(False)
    mask = ds["Mask"][:]
    # Avoid reading other grids for empty rows.
    hits = np.zeros(mask.shape, dtype=bool)
    for k in CONTRACT.policy.fire_mask_classes:
        hits |= mask == k
    rows, cols = np.nonzero(hits)

    def sample(var):
        if not len(rows):
            return []
        return var[:][rows, cols]

    dqf = sample(ds["DQF"])
    result = {}
    for name, p in CONTRACT.policy.quantities.items():
        var = ds[p.variable]
        meta = _variable_meta(var, p.variable)
        count = _scalar_count(ds, p.count_variable)
        selected = [
            _classify(meta, v)
            for v, m, d in zip(sample(var), mask[rows, cols], dqf, strict=True)
            if m in p.eligible_mask and d in p.eligible_dqf
        ]
        values = [x for x in selected if x.present and x.decoded is not None]
        stats = {k: _scalar_reported(ds, getattr(p, "reported_" + k))[0] for k in ("minimum", "maximum", "mean")}
        if (count if count is not None else len(selected)) != len(values):
            result[name] = "COUNT"
        elif not values:
            result[name] = "EMPTY"
        elif all(v is None for v in stats.values()):
            result[name] = "NO_STATS"
        else:
            points = [x.decoded for x in values]
            base = dict(minimum=min(points), maximum=max(points), mean=sum(points, Fraction()) / len(points))
            tol = {k: stat_tolerance(base[k], v, is_mean=k == "mean", count=len(points)) for k, v in stats.items() if v is not None}
            result[name] = build_lean_line(intervals=[(x.interval_lo, x.interval_hi) for x in values], reported=stats, tolerances=tol)
    return result


def decode(item):
    path, digest, old = item
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"changed source: {path}")
    with netCDF4.Dataset("memory", memory=data) as ds:
        if ds.dataset_name != path.name or ds.platform_ID != "G19":
            raise ValueError(path)
        claims = extract(ds)
    return dict(file=path.name, sha256=digest, claims=claims, baseline=old)


def inventory(receipts):
    slots = {}
    for receipt in receipts:
        for line in receipt.read_text().splitlines():
            row = json.loads(line)
            name = Path(row["key"]).name
            if row["interpretationId"] != CONTRACT.policy.policy_id or not name.startswith("OR_ABI-L2-FDCC-M"):
                raise ValueError(name)
            when = datetime.strptime(name.split("_s")[1][:11], "%Y%j%H%M")
            slot = when.replace(minute=when.minute // 5 * 5)
            if slot in slots:
                raise ValueError(f"duplicate slot {slot}")
            slots[slot] = (receipt.parent / "files" / name, row["sha256"], row["verification"])
    return slots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("receipts", nargs="+", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    slots = inventory(args.receipts)
    policy = hashlib.sha256()
    for path in [Path(__file__), *sorted(Path("ingest/fire").glob("*.py")), Path("shared/fire-contract-v1.json"), Path("uv.lock")]:
        policy.update(path.read_bytes())
    root = args.out / policy.hexdigest()
    root.mkdir(exist_ok=True, parents=True)
    print(root, len(slots), flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for day in sorted({s.date() for s in slots}):
            group = [slots[s] for s in sorted(slots) if s.date() == day]
            out = root / f"{day}.jsonl"
            expected = [(p.name, h, v) for p, h, v in group]
            if out.exists() and out.with_suffix(".sha256").read_text() == hashlib.sha256(out.read_bytes()).hexdigest():
                prior = [json.loads(line) for line in out.read_text().splitlines()]
                if [(r["file"], r["sha256"], r["baseline"]) for r in prior] == expected and all(
                    hashlib.sha256(p.read_bytes()).hexdigest() == h for p, h, _ in group
                ):
                    continue
            tmp = out.with_suffix(".tmp")
            with tmp.open("w") as stream:
                for record in pool.map(decode, group, chunksize=4):
                    print(json.dumps(record, sort_keys=True), file=stream)
            out.with_suffix(".sha256").write_text(hashlib.sha256(tmp.read_bytes()).hexdigest())
            tmp.replace(out)
            print(day, len(group), flush=True)


if __name__ == "__main__":
    main()
