import pandas as pd
from screen import json, out, times

a = pd.read_csv("newyear_storage.csv").query("fraction==1")
timeseries = times()[25:]
trace = []
for (cap, y, x), d in a.groupby(["cap", "y", "x"]):
    free = cap - d.swe.iloc[-1]
    reservoir = float(d.swe.iloc[-1] - 5000)
    if cap == 5000:
        continue
    assert free >= -0.01
    total = 0
    last = 0
    fill = 0 if free < 0.001 else None
    for i, t in enumerate(timeseries[: 24 * 31]):
        p = out / (t + ".json")
        if not p.exists():
            break
        v = next((k for k in json.loads(p.read_text())["cells"] if k[:2] == [y, x]), None)
        if not v or v[2] != 50000 or v[3] < 0:
            break
        total += 0.036 * v[3]
        last = i + 1
        if total >= free and fill is None:
            fill = i + 1
    trace.append([cap, y, x, free, reservoir, last, total, fill])
d = pd.DataFrame(trace, columns="cap y x remaining_space event_storage capped_hours subsequent_snow fastest_fill_h".split())
d.to_csv("displacement.csv", index=False)
print(d.round(2).to_string(index=False))
