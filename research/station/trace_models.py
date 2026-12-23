"""Full station-hour panel for the reconstructed EBUM roster, including rival predictions."""

import csv
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from trace_compare import VARS, WIDTH, observed, value

T = Path("../titanskies-data/trace412")


def main():
    with (T / "original.psv").open() as f:
        pub = {
            (datetime.fromisoformat(r["DATE"]).strftime("%Y%m%d%H%M"), int(r["STATION"][-5:])): r for r in csv.DictReader(f, delimiter="|")
        }
    groups = defaultdict(list)
    with (T / "notices.csv").open() as f:
        for r in csv.DictReader(f):
            if r["org"] == "EBUM" and r["stamp"] < "202612200000":
                groups[r["stamp"], r["bu"]].append(r)
    counts = Counter()
    models = ["named", "predecessor", "two", "five", "flat", "drop_missing"]
    with (T / "panel.csv").open("w") as stream:
        out = csv.writer(stream)
        out.writerow(
            [
                "stamp",
                "header",
                "sid",
                "variable",
                "width",
                "predicted_station",
                "occurrence",
                "rain_hours",
                "source_hash",
                "alt_hash",
                "published",
                "report",
                "source",
                "native",
                "mc",
                "qc",
                *models,
            ]
        )
        for (stamp, bu), g in sorted(groups.items()):
            g.sort(key=lambda r: int(r["sid"]))
            if len(g) != 13 or len({r["sid"] for r in g}) != 13:
                raise ValueError(stamp)
            for j, (k, width) in enumerate(zip(VARS, WIDTH, strict=True)):
                vector = [value(r, j, q) for r in g for q in range(width)]
                dense = [v for v in vector if v is not None]
                for i, r in enumerate(g):
                    row = pub.get((stamp, int(r["sid"])))
                    actual = observed(row, j)
                    meta = [
                        row[k + "_" + z] if row else ""
                        for z in ("Report_Type", "Source_Code", "Source_Station_ID", "Measurement_Code", "Quality_Code")
                    ]
                    donor = g[i // width]

                    def stride(n, g=g, i=i, j=j, width=width):
                        return value(g[i // n], j, i % n) if i % n < width else None

                    pred = [
                        value(r, j, 0),
                        value(g[i - 1], j, 0) if i else None,
                        stride(2),
                        stride(5),
                        vector[i],
                        dense[i] if i < len(dense) else None,
                    ]
                    period = [1, 3, 6, 12, 24][i % 5] if k == "precipitation" else None
                    out.writerow(
                        [
                            stamp,
                            bu,
                            r["sid"],
                            k,
                            width,
                            donor["sid"],
                            i % width + 1,
                            period,
                            r["sha256"],
                            donor["sha256"],
                            actual,
                            *meta,
                            *pred,
                        ]
                    )
                    for name, v in zip(models, pred, strict=True):
                        counts[k, name, "total"] += 1
                        if actual is None:
                            label = "both_absent" if v is None else "extra_prediction"
                        elif v is None:
                            label = "missed_publication"
                        else:
                            label = "equal" if actual == v else "different"
                        counts[k, name, label] += 1
    with (T / "models.csv").open("w") as f:
        out = csv.writer(f)
        fields = "total equal different both_absent extra_prediction missed_publication".split()
        out.writerow(["variable", "model", *fields])
        for k in VARS:
            for name in models:
                vals = [counts[k, name, z] for z in fields]
                if vals[0] != 936 or sum(vals[1:]) != 936:
                    raise ValueError(k)
                out.writerow([k, name, *vals])


if __name__ == "__main__":
    main()
