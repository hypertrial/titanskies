"""Design sensitivity for the reordering endpoint. Never grants prospective status."""

import csv
from pathlib import Path
from statistics import NormalDist

import duckdb
import numpy as np

T = Path("../titanskies-data/trace412")


def main():
    with duckdb.connect() as db:
        data = db.execute(f"""select sid,org||bu,date_trunc('week',strptime(stamp,'%Y%m%d%H%M')),
          (reading=pred)::int-(reading=own)::int, (reading=pred)::int-(reading=stale)::int
          from '{T}/reorder-*.parquet' where edition='18'
          and outcome not in ('missing_input','tie','no_eligible_pair','ambiguous')
          order by stamp,sid,org,bu""").fetchall()
    if len(data) != 574:
        raise ValueError("coverage")
    # Crossed cluster bootstrap of paired score differences. Do not equate clusters with independent trials.
    rng = np.random.default_rng(412)
    groups = [np.unique([r[k] for r in data], return_inverse=True) for k in range(3)]
    sizes = [len(g) for g, _ in groups]
    effects = np.array([r[3:] for r in data], dtype=float)
    cutoff = NormalDist().inv_cdf(1 - 0.05 / (2 * 2))
    with (T / "power.csv").open("w") as f:
        out = csv.writer(f)
        out.writerow(
            ["stations", "families", "weeks_in_archive", "weeks_drawn", "alternative", "difference", "sd", "power_at_0.10", "status"]
        )
        for weeks in (30, 52, 78, 104):
            sims = []
            for _ in range(50):
                w = np.ones((100, len(data)))
                for (g, i), n in zip(groups, [sizes[0], sizes[1], weeks], strict=True):
                    w *= rng.multinomial(n, np.full(len(g), 1 / len(g)), size=100)[:, i]
                totals = w.sum(axis=1)
                ok = totals > 0
                sims.append((w[ok] @ effects) / totals[ok, None])
            draws = np.concatenate(sims)
            for i, k in enumerate(["named", "previous"]):
                sd = draws[:, i].std(ddof=1)
                power = np.mean(draws[:, i] - draws[:, i].mean() + 0.1 > cutoff * sd)
                out.writerow(
                    [*sizes, weeks, k, effects[:, i].mean(), sd, power, "insufficient clusters" if min(sizes) < 30 else "planning only"]
                )


if __name__ == "__main__":
    main()
