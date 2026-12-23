"""Decode the preserved public WIS2 notices. Metadata and report order remain separate."""

import base64
import csv
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

T = Path("../titanskies-data/trace412")
E = T / "external"
KEYS = {
    "airTemperature": 100,
    "windSpeed": 10,
    "nonCoordinatePressure": 0.1,
    "windDirection": 1,
    "relativeHumidity": 1,
    "pressureReducedToMeanSeaLevel": 0.1,
    "dewpointTemperature": 100,
    "totalPrecipitationOrTotalWaterEquivalent": 10,
}


def scaled(x, scale):
    import eccodes as ec

    if x in (ec.CODES_MISSING_LONG, ec.CODES_MISSING_DOUBLE):
        return None
    if abs(x * scale - round(x * scale)) > 1.0e-6:
        raise ValueError((x, scale))
    return round(x * scale)


def utc_minute(text):
    instant = datetime.fromisoformat(text)
    if instant.tzinfo is None or instant.second or instant.microsecond:
        raise ValueError("expected an exact minute with UTC offset")
    return instant.astimezone(UTC).strftime("%Y%m%d%H%M")


def decode(a):
    import eccodes as ec

    if "content" not in a:
        from re import fullmatch

        name = a["data_id"].split("-0-")[-1]
        if not fullmatch(r"[0-9]{5}_[0-9]{8}T[0-9]{6}", name):
            raise ValueError("unrecognized remote payload")
        raw = (E / (name + ".bufr4")).read_bytes()
        a = dict(a, content=dict(encoding="base64", size=len(raw), value=base64.b64encode(raw)))
    if a["content"]["encoding"] != "base64" or a["integrity"]["method"] != "sha512":
        raise ValueError("integrity method")
    b = base64.b64decode(a["content"]["value"], validate=True)
    if len(b) != a["content"]["size"] or hashlib.sha512(b).digest() != base64.b64decode(a["integrity"]["value"], validate=True):
        raise ValueError("payload digest")
    if b[:4] != b"BUFR" or int.from_bytes(b[4:7], "big") != len(b) or b[-4:] != b"7777":
        raise ValueError("framing")
    h = ec.codes_new_from_message(b)
    try:
        if ec.codes_get(h, "numberOfSubsets") != 1:
            raise ValueError("multi-subset")
        ec.codes_set(h, "unpack", 1)

        def scalar(k):
            return None if ec.codes_is_missing(h, k) else ec.codes_get(h, k)

        if not any(d in (307080, 307091, 307096) for d in ec.codes_get_array(h, "unexpandedDescriptors")):
            raise ValueError("outside supported surface templates")
        yy, mo, dd, hh, mm = [scalar("#1#" + k) for k in ("year", "month", "day", "hour", "minute")]
        stamp = datetime(yy, mo, dd, hh, mm).strftime("%Y%m%d%H%M")
        if stamp != utc_minute(a["datetime"]):
            raise ValueError("time key")
        block, station = scalar("blockNumber"), scalar("stationNumber")
        sid = None if block is None or station is None else block * 1000 + station
        meta = a["wigos_station_identifier"]
        if meta.startswith("0-20000-0-") and sid != int(meta.split("-")[-1]):
            raise ValueError("identity")
        arrays = []
        for k, scale in KEYS.items():
            arrays.append([scaled(x, scale) for x in ec.codes_get_array(h, k)] if ec.codes_is_defined(h, k) else [])
        gts = a.get("gts") or {}
        profile = ".".join(map(str, ec.codes_get_array(h, "unexpandedDescriptors")))
        head = [stamp, sid, meta, gts.get("cccc"), gts.get("ttaaii"), profile, a["pubtime"], a["id"], hashlib.sha256(b).hexdigest()]
        if head[3] == "EBUM":
            if profile != "301150.307096" or [len(x) for x in arrays] != [2, 2, 2, 2, 2, 1, 1, 5] or len(b) != 399:
                raise ValueError("unexpected EBUM profile")
            if scalar("#6#timePeriod") != -10:
                raise ValueError("wind period")
        return b, head, arrays
    finally:
        ec.codes_release(h)


def main():
    import eccodes as ec

    files = sorted(E.glob("synop*.json")) + sorted(p for p in E.glob("??-*:*.json") if not p.name.startswith("be-urn"))
    seen = set()
    counts = Counter()
    with (T / "notices.csv").open("w") as stream, (T / "wis-errors.csv").open("w") as err, (T / "ebum.bin").open("wb") as raw:
        out = csv.writer(stream)
        out.writerow(
            "stamp sid wigos org bu profile pubtime uuid sha256 t w p wd rh sl dew rain t2 w2 p2 wd2 rh2 rain2 rain3 rain4 rain5".split()
        )
        for path in files:
            page = json.loads(path.read_bytes())
            if len(page["features"]) != page["numberReturned"]:
                raise ValueError(path)
            for item in page["features"]:
                a = item["properties"]
                try:
                    if a["id"] in seen:
                        raise ValueError("duplicate notice")
                    seen.add(a["id"])
                    b, head, arrays = decode(a)
                except (KeyError, ValueError, ec.CodesInternalError) as exc:
                    csv.writer(err).writerow([path.name, a.get("id"), str(exc)])
                    counts[path.name, "rejected"] += 1
                    continue

                def get(i, j=0, arrays=arrays):
                    return arrays[i][j] if j < len(arrays[i]) else None

                if head[3] == "EBUM":
                    raw.write(b)
                out.writerow(head + [get(i) for i in range(8)] + [get(i, 1) for i in range(5)] + [get(7, j) for j in range(1, 5)])
                counts[path.name, "ok"] += 1
            print(path, counts[path.name, "ok"], counts[path.name, "rejected"], flush=True)


if __name__ == "__main__":
    main()
