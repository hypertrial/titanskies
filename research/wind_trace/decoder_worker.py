"""Run with the isolated NCEPLIBS Python interpreter; emit only GOES vectors."""

import datetime as dt
import gzip
import json
import math
import sys

import ncepbufr
import numpy as np

SATELLITES = {270: "G16", 271: "G17", 272: "G18", 273: "G19"}
KEYS = "SAID CLATH CLONH PRLC WDIR WSPD YEAR MNTH DAYS HOUR MINU SECO"


def run(path, output, stream):
    supported = {"NC005030", "NC005031", "NC005032", "NC005034", "NC005039"}
    if stream == "satwhr":
        supported.add("NC005099")
    count = 0
    messages = 0
    bufr = ncepbufr.open(path)
    try:
        with gzip.open(output, "wt", encoding="utf-8", compresslevel=1) as target:
            while bufr.advance() == 0:
                messages += 1
                if bufr.msg_type not in supported:
                    continue
                subset = 0
                while bufr.load_subset() == 0:
                    subset += 1
                    data = np.ma.asarray(bufr.read_subset(KEYS)).reshape(-1)
                    if len(data) != 12 or np.ma.getmaskarray(data).any():
                        continue
                    a = [float(x) for x in data]
                    if not all(math.isfinite(x) for x in a) or a[0] not in SATELLITES:
                        continue
                    try:
                        timestamp = dt.datetime(*(int(x) for x in a[6:12]), tzinfo=dt.UTC).timestamp()
                    except ValueError:
                        continue
                    if not (-90 <= a[1] <= 90 and -180 <= a[2] <= 360 and 0 < a[3] <= 110000 and 0 <= a[4] <= 360 and 0 <= a[5] <= 155):
                        continue
                    channels = np.ma.asarray(bufr.read_subset("CHNM")).compressed()
                    channels = [int(x) for x in channels if math.isfinite(x) and 1 <= x <= 16 and x == int(x)]
                    band = channels[0] if channels and len(set(channels)) == 1 else None
                    row = dict(
                        satellite=SATELLITES[int(a[0])],
                        band=band,
                        lat=a[1],
                        lon=a[2],
                        pressure=a[3] / 100,
                        direction=a[4],
                        speed=a[5],
                        time=timestamp,
                        message=messages,
                        subset=subset,
                        report_type=bufr.msg_type,
                    )
                    target.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
                    count += 1
    finally:
        bufr.close()
    return {"messages": messages, "rows": count}


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[2], sys.argv[3], sys.argv[1])))
