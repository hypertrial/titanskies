"""Compare every subset with NCEP in order. Never collapse missing or repeated slots."""

import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

D = Path("../titanskies-data")
OUT = D / "world-order"


def group(entry):
    day, n, _, _ = entry
    files = sorted((OUT / "raw").glob(day + "*.psv"))
    for _ in range(900):
        if len(files) == int(n):
            break
        time.sleep(1)
        files = sorted((OUT / "raw").glob(day + "*.psv"))
    if len(files) != int(n):
        raise ValueError(day)
    daily = defaultdict(list)
    runs = []
    total = 0
    with (D / f"station-audit/{day}.ncep").open("rb") as stream:
        for path in files:
            prior = None
            with path.open("rb") as rows:
                for i, row in enumerate(rows):
                    sid, stamp, org, bu, seq, t, w, p, d, msg, number = row.rstrip().split(b"|")
                    values = list(map(int, next(stream).split(b",")[:10]))
                    if int(number) != i or (int(t), int(w), int(p)) != (max(-1, values[7]), max(-1, values[8]), max(-1, values[9] // 10)):
                        raise ValueError((path, i))
                    keyed = min(values[:7]) >= 0
                    if keyed and (int(sid) != values[0] * 1000 + values[1] or int(stamp) != int("".join(f"{z:02d}" for z in values[2:7]))):
                        raise ValueError((path, i, "key"))
                    key = (stamp, org, bu, seq)
                    if key != prior:
                        runs.append([])
                    prior = key
                    record = (total, int(sid), int(t), int(w), int(p), int(d))
                    runs[-1].append(record)
                    if keyed:
                        daily[key].append((record, runs[-1], len(runs[-1]) - 1))
                    total += 1
        if stream.read(1):
            raise ValueError("unread NCEP records")
    target = OUT / "groups" / (day + ".psv")
    tmp = target.with_suffix(".tmp")
    with tmp.open("w") as out:
        for key, records in daily.items():
            stamp, org, bu, seq = (x.decode("ascii") for x in key)
            for pos, (r, run, j) in enumerate(records):
                out.write(
                    f"{r[1]:05d}|{stamp}|{org}|{bu}|{seq}|{r[0]}|{pos}|{len(records)}|{j}|{len(run)}|{records[0][0][0]}|{run[0][0]}|"
                    + "|".join(map(str, (*r[2:], *records[pos // 2][0], *run[j // 2])))
                    + "\n"
                )
    tmp.replace(target)
    return day, total, sum(map(len, daily.values()))


if __name__ == "__main__":
    (OUT / "groups").mkdir(exist_ok=True)
    jobs = sorted(line.split() for line in (D / "radius/replay.log").read_text().splitlines())
    with ProcessPoolExecutor(4) as pool:
        for result in pool.map(group, jobs):
            print(*result, flush=True)
