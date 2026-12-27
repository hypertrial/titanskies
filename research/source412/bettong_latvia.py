"""Independent Latvia source reconciliation; local snapshot identity is not provenance.

Run with the installed Bettong interpreter and a new private output path.
Original data and generated evidence stay outside the repository.
"""

import csv
import gzip
import hashlib
import json
import resource
import runpy
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
from bettong.correspondence import compare
from bettong.errors import ValidationError

ROOT = Path(__file__).resolve().parents[3]
A = ROOT / "titanskies-data/station-audit"
E = ROOT / "publications/papers/source412/evidence/Source412-v1/attribution"
META = ROOT / "titanskies-data/rainfall-verification-v1/pilot-c/meteo_stacijas.csv"
FIELDS = (
    "predicted_triple",
    "sea_named",
    "sea_alternative",
    "national_both_present",
    "national_own_published",
    "national_own_raw",
    "national_alternative_published",
)


def require(x, msg):
    if not x:
        raise ValueError(msg)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def scaled(x):
    v = Decimal(str(x)) * 1000
    require(v == int(v), "precision")
    return int(v)


def same(a, b):
    return a is not None and b is not None and a == b


def comparison(station, packet, position):
    """Parse one reader's station and 26-report packet spellings independently."""
    indices = (11, 41, 23, 29)
    names = ("published", "named", "alternative")
    raw = tuple(station[i] for i in indices)
    result = [(names[0], raw, tuple(scaled(x) for x in raw))]
    for name, report in zip(names[1:], (packet[position], packet[position // 2]), strict=True):
        spellings = tuple(report[i] for i in (7, 8, 9, 10))
        t, w, p, sea = map(int, spellings)
        result.append((name, spellings, ((t - 27315) * 10, w * 100, p * 10, sea * 10)))
    return result


def reconcile_group(native, packet):
    """Bind all 26 report identities, timestamps and raw field spellings."""
    require(len(native) == len(packet) == 26, "incomplete packet")
    for row, decoded in zip(native, packet, strict=True):
        require(len(row) >= 13 and row[:10] + [row[12]] == decoded, "packet identity or value disagreement")


def main(destination):
    started = time.monotonic()
    require(digest(META) == "e420297f54a572d6cae94ab5c7cc78b708ec731a0c4e83bd0ab57ea0bc8b8d52", "metadata pin")
    flags = E / "tables/latvia-flags.csv.gz"
    require(digest(flags) == "3de6408b3d5b0a5a0e381d5e424e671d22c9bac5bc82088e5af5595c6307af8e", "flags pin")
    agency = E / "tables/agency.csv"
    require(digest(agency) == "6c601277f43723353b00823941e5e1d83e0e1604b2eb3d902a5c0a81dafb9e4d", "table pin")
    with gzip.open(flags, "rt", newline="") as f:
        rr = csv.DictReader(f)
        require(rr.fieldnames == ["station", "minute", *FIELDS], "columns")
        released = {(r["station"], r["minute"]): r for r in rr}
    require(len(released) == 54690, "released count")
    with META.open(encoding="utf-8-sig", newline="") as f:
        candidates = [
            (r["STATION_ID"], r["WMO_ID"])
            for r in csv.DictReader(f)
            if r["BEGIN_DATE"] <= "2026.03.29" and r["END_DATE"] >= "2026.12.22" and r["WMO_ID"].isdigit()
        ]
    site = {a: int(b) for a, b in candidates if sum(x == a or y == b for x, y in candidates) == 1}
    snapshots = sorted(A.glob("lv-*.json"))
    require(len(snapshots) == 39, "39 national files")
    ledger = E.parent / "retrieval.csv"
    # Isolated Python omits the script directory from its module search path.
    load_ledger = runpy.run_path(str(Path(__file__).resolve().with_name("bettong_inventory.py")))["load_ledger"]

    entries = [r for r in load_ledger(ledger) if r["source"] == "Latvia"]
    trusted = {r["file"]: (r["sha256"], int(r["bytes"])) for r in entries}
    require(len(entries) == len(trusted) == 39 and set(trusted) == {p.name for p in snapshots}, "national manifest coverage")
    pins = {str(p.relative_to(ROOT)): digest(p) for p in snapshots}
    require(all((pins[str(p.relative_to(ROOT))], p.stat().st_size) == trusted[p.name] for p in snapshots), "national manifest mismatch")
    grouped = defaultdict(list)
    for p in snapshots:
        data = json.loads(p.read_text(), parse_float=Decimal)
        for r in data["result"]["records"]:
            if r["STATION_ID"] in site:
                grouped[(site[r["STATION_ID"]], r["DATETIME"])].append((r["ABBREVIATION"], r["VALUE"]))
    national = {}
    for k, rows in grouped.items():
        d = dict(rows)
        if len(rows) == 3 and set(d) == {"TDRY", "WNS10", "PRSS"} and all(d[n] is not None for n in ("TDRY", "WNS10", "PRSS")):
            national[k] = tuple(scaled(d[n]) for n in ("TDRY", "WNS10", "PRSS"))
    del grouped
    times = {k[1] for k in released}
    groups = {}
    group_words = {}
    for path in sorted(A.glob("*.ncep")):
        with path.open("rb") as f:
            for line in f:
                if not line.startswith(b"26,422,"):
                    continue
                block = [line] + [next(f) for _ in range(25)]
                r = [list(map(int, x.split(b","))) for x in block]
                require(all(x[0] == 26 and x[2:7] == r[0][2:7] for x in r), "ncep group")
                stamp = datetime(*r[0][2:7]).isoformat()
                if stamp in times:
                    require(stamp not in groups, "ambiguous ncep group")
                    groups[stamp] = r
                    group_words[stamp] = [x.decode("ascii").strip().split(",") for x in block]
    require(set(groups) == times, "ncep coverage")
    packet_path = A / "packet.csv"
    require(digest(packet_path) == "47ad52837d58508804c42278ca9874e46f5fd9fc33d3e4dfe1db0204dba44fe0", "packet pin")
    packet_groups = {}
    with packet_path.open(newline="") as f:
        reader = csv.reader(f)
        while first := next(reader, None):
            block = [first] + [next(reader) for _ in range(25)]
            require(all(len(row) == 11 for row in block) and first[:2] == ["26", "422"], "packet shape")
            require(all(row[0] == "26" and row[2:7] == first[2:7] for row in block), "packet group")
            stamp = datetime(*map(int, first[2:7])).isoformat()
            if stamp in times:
                require(stamp not in packet_groups, "duplicate packet")
                packet_groups[stamp] = block
    require(set(packet_groups) == times, "packet coverage")
    for stamp in sorted(times):
        reconcile_group(group_words[stamp], packet_groups[stamp])
    chosen = {}
    with (A / "order18.txt").open() as f:
        for head in f:
            sid, stamp, pos, packed = head.split()
            row = next(f).rstrip("\n")
            key = (sid, stamp)
            require(key in released and key not in chosen, "selection")
            g = groups[stamp]
            i = int(pos)
            require(0 <= i < 26 and sid == str(26000 + g[i][1]), "position")
            require(packed == ",".join(str(v) for x in g for v in x[7:10]), "packed source")
            chosen[key] = (i, row)
    require(set(chosen) == set(released), "selection completeness")
    # Compare every retained selected line with its original station extract.
    matched = set()
    station_rows = {}
    for sid in sorted({k[0] for k in chosen}):
        path = A / f"18_GHCNh_LGM000{sid}_2026.psv"
        with path.open(newline="") as f:
            reader = csv.reader(f, delimiter="|")
            h = next(reader)
            require(
                [h[i] for i in (11, 23, 29, 41)] == ["temperature", "station_level_pressure", "sea_level_pressure", "wind_speed"],
                "source schema",
            )
            for row in reader:
                key = (sid, row[2])
                if key in chosen:
                    require(key not in matched and "|".join(row) == chosen[key][1], "original station row")
                    matched.add(key)
                    station_rows[key] = row
    require(matched == set(chosen), "station coverage")
    totals = Counter()
    for (sid, stamp), (i, line) in chosen.items():
        row = line.split("|")
        g = groups[stamp]
        own, donor = g[i], g[i // 2]
        require(row[0] == "LGM000" + sid and row[2] == stamp and row[33:35] == ["412", "WMO-" + sid] and row[29], "station identity")
        pub = tuple(scaled(row[j]) for j in (11, 41, 23))

        def raw(x):
            return ((x[7] - 27315) * 10, x[8] * 100, x[9] * 10)

        sea = scaled(row[29])
        ownsea = own[12] * 10
        donorsea = donor[12] * 10
        a = national.get((int(sid), stamp))
        b = national.get((26000 + donor[1], stamp))
        native = [[*x[:10], x[12]] for x in group_words[stamp]]
        first = comparison(row, native, i)
        second = comparison(station_rows[(sid, stamp)], packet_groups[stamp], i)
        result = compare(("published", "named", "alternative"), first, second, fields=3)
        vals = (
            "alternative" in result.matches,
            result.differences[0][3] == 0,
            result.differences[1][3] == 0,
            a is not None and b is not None,
            same(pub, a),
            same(raw(own), a),
            same(pub, b),
        )
        require(vals[0] == same(pub, raw(donor)) and vals[1] == (sea == ownsea) and vals[2] == (sea == donorsea), "bettong comparison")
        require(
            all(str(int(v)) == released[(sid, stamp)][name] for name, v in zip(FIELDS, vals, strict=True)),
            "flag mismatch " + str((sid, stamp)),
        )
        totals.update({name: int(v) for name, v in zip(FIELDS, vals, strict=True)})
        totals["double"] += int(vals[5] and vals[6])
    # Rebuild the offset table from selected source values and the retained
    # candidate-identification projection. Check its fields against source rows.
    projected = {}
    for p in sorted(A.glob("18-*.parquet")):
        for batch in pq.ParquetFile(p).iter_batches(batch_size=4096):
            for r in batch.to_pylist():
                if r["org"] != "UMRR":
                    continue
                stamp = datetime.strptime(r["stamp"], "%Y%m%d%H%M").isoformat()
                key = (r["sid"], stamp)
                require(key in chosen and key not in projected, "projection selection")
                projected[key] = r
    require(set(projected) == set(chosen), "projection coverage")
    stats = {d: Counter() for d in range(-3, 4)}
    stations = {d: set() for d in stats}
    supported = {d: set() for d in stats}
    for (sid, stamp), r in projected.items():
        i, line = chosen[(sid, stamp)]
        row = line.split("|")
        own = groups[stamp][i]
        pub = tuple(scaled(row[j]) for j in (11, 41, 23))
        raw = ((own[7] - 27315) * 10, own[8] * 100, own[9] * 10)
        require(tuple(r[k] for k in ("pt", "pw", "pp")) == pub and tuple(r[k] for k in ("t", "w", "p")) == raw, "projection values")
        for d, s in stats.items():
            t = (datetime.fromisoformat(stamp) + timedelta(hours=d)).isoformat()
            a = national.get((int(sid), t))
            if a is None:
                continue
            b = national.get((int(r["exact_id"]), t)) if r["exact_n"] == 1 and r["exact_id"] is not None else None
            local = same(a, raw)
            published = same(a, pub)
            other = same(b, pub)
            s.update(
                n=1,
                local_matches=int(local),
                published_matches=int(published),
                paired=int(b is not None),
                alternative=int(other),
                paired_matches=int(local and other),
                stable_pairs=int(local and other and r["separated"] and r["ids"] == 1),
            )
            stations[d].add(sid)
            if local and other:
                supported[d].add(sid)
    with agency.open(newline="") as f:
        expected = list(csv.DictReader(f))
    for r in expected:
        d = int(r["delta"])
        stats[d]["stations"] = len(stations[d])
        stats[d]["supported_stations"] = len(supported[d])
        require(all(int(r[k]) == stats[d][k] for k in r if k != "delta"), "table mismatch " + str(d))
    require(all(digest(ROOT / p) == h for p, h in pins.items()), "national input changed")
    sample = min(times)
    for column in (1, 6):
        altered = [x.copy() for x in packet_groups[sample]]
        altered[2][column] = str(int(altered[2][column]) + 1)
        try:
            reconcile_group(group_words[sample], altered)
        except ValueError:
            continue
        raise AssertionError("accepted substituted identity or minute")
    # Negative controls include altered value, reordered/absent reader rows and wrong frame.
    require(not same((1, 2, 3), (1, 2, 4)), "value negative")
    row = ("a", ("1",), (1,))
    bad = ("b", ("1",), (1,))
    for frame, left, right in [(("a", "b"), [row, bad], [bad, row]), (("a", "b"), [row, bad], [row]), (("a", "a"), [row, row], [row, row])]:
        try:
            compare(frame, left, right, fields=1)
        except ValidationError:
            pass
        else:
            raise ValueError("negative control accepted")
    output = {
        "scope": (
            "Source reconciliation with retained snapshots, not independent acquisition; "
            "projection controls Table 2 candidate identities and selection."
        ),
        "selected": len(chosen),
        "minutes": len(times),
        "stations": len({k[0] for k in chosen}),
        "flags": dict(totals),
        "table2": {str(k): dict(v) for k, v in stats.items()},
        "negative_controls": [
            "station-only change",
            "minute-only change",
            "altered value",
            "reader reorder",
            "missing row",
            "duplicate frame",
        ],
        "national_snapshot_sha256_observed": pins,
        "limitations": [
            "National snapshots are authenticated to the published retrieval ledger; this does not establish independent acquisition.",
            "NCEP files and station extracts are retained derived extracts; archive-level provenance "
            "and complete independent selection are not established by this run.",
            "Bettong compares separate station/order and NCEP/packet parses; both pairs have a "
            "shared underlying origin and do not establish independent acquisition.",
        ],
    }
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    require(peak < 2_000_000_000, "process memory limit exceeded")
    output["self_peak_rss_bytes"] = peak
    output["elapsed_seconds"] = time.monotonic() - started
    with destination.open("x") as sink:
        sink.write(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps({"selected": len(chosen), "flags": dict(totals), "table2": {str(k): dict(v) for k, v in stats.items()}}, sort_keys=True)
    )


if __name__ == "__main__":
    _, output_path = sys.argv
    main(Path(output_path))
