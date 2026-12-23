"""Generate Lean checks of field streams for multi-station, single-time BUFR frames."""

import json
import sys
from pathlib import Path

from .trace_wis import KEYS


def option(value):
    return "none" if value is None else f"some ({int(value)})"


def emit(source, output):
    groups = fields = 0
    with source.open() as src, output.open("x") as f:
        print(
            """import Boundary412
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000
def stream (ids : List Nat) (rows : List (List (Option Int))) (width : Nat)
    (forecast : List (Nat × Nat × Nat × Option Int × Option Int)) : Bool :=
  width > 0 && rows.length == ids.length && rows.all (fun r => r.length == width) &&
  forecast.length == rows.length &&
  (List.range ids.length).all (fun i =>
    match forecast[i]?, rows[i]?, rows.flatten[i]? with
    | some (target,donor,rank,own,pred), some r, some v =>
      ids[i]? == some target && ids[i/width]? == some donor && rank == i%width+1 &&
      some own == r[0]? && pred == v
    | _,_,_ => false)
""",
            file=f,
        )
        for line in src:
            env = json.loads(line)
            for d in env["frames"]:
                if not d.get("predictions") or d["n"] < 2:
                    continue
                groups += 1
                ids = [r["sid"] for r in d["rows"]]
                if len(ids) != d["n"]:
                    raise ValueError("roster")
                for j, k in enumerate(KEYS):
                    forecasts = [p for p in d["predictions"] if p["field"] == k]
                    if not forecasts:
                        continue
                    width = forecasts[0]["width"]
                    if any(p["width"] != width for p in forecasts):
                        raise ValueError("inconsistent widths")
                    cells = ",".join("[" + ",".join(map(option, r["cells"][j])) + "]" for r in d["rows"])
                    records = ",".join(
                        f"({p['target']},{p['donor']},{p['occurrence']},{option(p['own'])},{option(p['pred'])})" for p in forecasts
                    )
                    print(f"example : stream {ids} [{cells}] {width} [{records}] = true := by decide +kernel", file=f)
                    fields += len(forecasts)
    if not fields:
        raise ValueError("empty")
    print(groups, fields)


if __name__ == "__main__":
    emit(*map(Path, sys.argv[1:]))
