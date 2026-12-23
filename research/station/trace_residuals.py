"""Preserve disagreements with Latvia's national archive and failures of two strong predictors."""

import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path

import duckdb
from corroborate import A, national, reports

T = Path("../titanskies-data/trace412")


def latvia():
    lv = national()
    groups = reports()
    with (T / "latvia-residuals.csv").open("w") as f:
        out = csv.writer(f)
        out.writerow(
            ["edition", "stamp", "sid", "donor", "own_diff", "donor_diff", "own_dt", "own_dw", "own_dp", "donor_dt", "donor_dw", "donor_dp"]
        )
        for edition, expected in [("18", 3365), ("21", 3416)]:
            patterns = Counter()
            with (A / f"order{edition}.txt").open() as stream:
                for header in stream:
                    sid, stamp, pos, _ = header.split()
                    sid, pos = int(sid), int(pos)
                    line = next(stream).split("|")
                    g = groups[str(stamp)]
                    own = g[pos]
                    donor = g[pos // 2][1] + 26000
                    if sid != 26000 + own[1]:
                        raise ValueError(stamp)
                    raw = (Decimal(own[7] - 27315) / 100, Decimal(own[8]) / 10, Decimal(own[9]) / 100)
                    pub = tuple(Decimal(line[i]) for i in (11, 41, 23))
                    residuals = [v - w for key, ref in [(sid, raw), (donor, pub)] for v, w in zip(lv[key, str(stamp)], ref, strict=True)]
                    if any(residuals):
                        label = tuple(
                            "".join(k for k, x in zip("TWP", r, strict=True) if x) or "ok" for r in (residuals[:3], residuals[3:])
                        )
                        patterns[label] += 1
                        out.writerow([edition, stamp, sid, donor, *label, *residuals])
            if patterns.total() != expected:
                raise ValueError(edition)
            print(edition, patterns)


if __name__ == "__main__":
    latvia()
    with duckdb.connect() as db:
        db.execute(f"""copy (select edition,station,stamp,sid,pos,donor,result,pt,pw,pp,dt,dw,dp,t,w,p
         from '{T.parent}/world-order/cases-*.parquet' where edition in ('18','21') and station[:2] in ('EN','MX') and not hit
         order by all) to '{T}/exceptions.csv' (header)""")
