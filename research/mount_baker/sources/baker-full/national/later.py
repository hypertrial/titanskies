import pandas as pd
from screen import json, out, times


def diagnostics():
    seq = times()
    results = []
    for start in ["2024010123", "2025010700", "2025031500", "2025121100"]:
        cells = [(3133, 572), (3133, 573), (3134, 573)]
        if start != "2024010123":
            cells.insert(0, (3132, 573))
        t0 = seq.index(start)
        for y, x in cells:
            found = {}
            n = 0
            for t in seq[t0 + 1 :]:
                p = out / (t + ".json")
                if not p.exists():
                    break
                d = json.loads(p.read_text())
                n += 1
                v = next((s for j, i, s, q in d["cells"] if (j, i) == (y, x)), None)
                for k in [1, 10, 50, 100]:
                    if v is None or v <= 50000 - 10 * k:
                        found.setdefault(k, t)
                if len(found) == 4:
                    break
            results.append([start, y, x, n, *[found.get(k) for k in [1, 10, 50, 100]]])
    pd.DataFrame(results, columns="event y x contiguous_hours space1 space10 space50 space100".split()).to_csv("later.csv", index=False)


if __name__ == "__main__":
    diagnostics()
