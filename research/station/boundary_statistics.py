"""Check descriptor order on the original uncompressed streams before interpreting repeated fields."""

import json
import sys
from collections import Counter
from hashlib import sha512
from pathlib import Path

from .boundary_order import frames

BLOCK = ["nonCoordinatePressure", "windDirection", "windSpeed", "airTemperature", "relativeHumidity"]


def blocks(handle):
    import eccodes as ec

    it = ec.codes_bufr_keys_iterator_new(handle)
    names = []
    markers = []
    try:
        while ec.codes_bufr_keys_iterator_next(it):
            key = ec.codes_bufr_keys_iterator_get_name(it)
            if key.endswith("#firstOrderStatistics") and ec.codes_get(handle, key) == 9:
                markers.append(len(names))
            names.append(key.split("#")[-1])
    finally:
        ec.codes_bufr_keys_iterator_delete(it)
    return [names[i + 1 : i + 6] for i in markers]


def check(path):
    import eccodes as ec

    counts = Counter()
    with path.open() as stream:
        for line in stream:
            entry = json.loads(line)
            if not entry["frames"]:
                continue
            raw = (path.parent / entry["file"]).read_bytes()
            if sha512(raw).hexdigest() != entry["sha512"]:
                raise ValueError("digest")
            header = raw.split(b"\r\r\n", 1)[0].replace(b" ", b"").decode()
            for b, d in zip(frames(raw, header), entry["frames"], strict=True):
                if not d.get("predictions") or d["n"] < 2:
                    continue
                counts["groups"] += 1
                counts["fields"] += len(d["predictions"])
                counts["subsets"] += d["n"]
                if d["compressed"] or not all(len(r["cells"][0]) == 2 for r in d["rows"]):
                    continue
                h = ec.codes_new_from_message(b)
                try:
                    ec.codes_set(h, "unpack", 1)
                    if blocks(h) != [BLOCK] * d["n"] or any(r["statistics"] != [9, None] for r in d["rows"]):
                        counts["unresolved_groups"] += 1
                        continue
                    counts["code9_groups"] += 1
                    counts["code9_subsets"] += d["n"]
                finally:
                    ec.codes_release(h)
    return counts


if __name__ == "__main__":
    print(check(Path(sys.argv[1])))
