"""Screen SATWND subsets with NOAA's isolated PREPBUFR reader."""

import collections
import json
import math
import sys

import ncepbufr
import numpy as np


def run(path):
    bufr = ncepbufr.open(path)
    counts = collections.Counter()
    qualities = collections.Counter()
    offsets = []
    vectors = 0
    try:
        while bufr.advance() == 0:
            if bufr.msg_type != "SATWND":
                continue
            while bufr.load_subset() == 0:
                head = np.ma.asarray(bufr.read_subset("SAID DHR"))
                wind = np.ma.asarray(bufr.read_subset("POB UOB VOB WQM"))
                if head.shape != (2, 1):
                    counts["unknown"] += 1
                    continue
                said, hour = head[:, 0]
                counts[str(int(said)) if not np.ma.is_masked(said) and math.isfinite(said) else "unknown"] += 1
                if not np.ma.is_masked(hour) and math.isfinite(hour):
                    offsets.append(float(hour))
                if wind.size:
                    vectors += int(np.all(~np.ma.getmaskarray(wind[:3]), axis=0).sum())
                    qualities.update(str(int(x)) for x in wind[3].compressed() if math.isfinite(x))
    finally:
        bufr.close()
    return dict(
        satellite_ids=dict(counts),
        subsets=sum(counts.values()),
        complete_wind_levels=vectors,
        wind_quality_marks=dict(qualities),
        offset_hours=[min(offsets), max(offsets)] if offsets else None,
    )


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1])))
