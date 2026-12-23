"""Independent NC000101 framing and full-subset Lean witnesses for the Brazilian tests."""

import hashlib
import sys
import tarfile
from collections import defaultdict
from pathlib import Path

from .falsify import digest
from .falsify_proof import POLICY, SCORES, checked, vector
from .falsify_reconstruct import GAPS, load, write
from .falsify_recovery import PIN

DAYS = {
    "20261216": "74a1c845fabd6c6480f52ab7adc5014df9ee6742e70cf49023b24657594564bd",
    "20261219": "465c9da444abf18068744ad0d9931579b08b98c7b80cd2125437d73750156c0b",
}


def subsets(data):
    cursor = 0
    while (j := data.find(b"BUFR", cursor)) >= 0:
        n = int.from_bytes(data[j + 4 : j + 7], "big")
        frame = data[j : j + n]
        if n < 24 or n != len(frame) or frame[-4:] != b"7777":
            raise ValueError("BUFR length")
        cursor = j + n
        if frame[17] != 101:
            continue
        s = 8 + int.from_bytes(frame[8:11], "big")
        if frame[15] & 128:
            s += int.from_bytes(frame[s : s + 3], "big")
        d = s + int.from_bytes(frame[s : s + 3], "big")
        if s + 7 > d or d + 4 > n - 4:
            raise ValueError("section boundaries")
        if not any(frame[i : i + 2] == b"\xf3\x33" for i in range(s + 7, d - 1, 2)):
            continue
        if frame[7] != 3 or frame[s + 6] & 64:
            raise ValueError("profile")
        end = d + int.from_bytes(frame[d : d + 3], "big")
        if end > n - 4:
            raise ValueError("section length")
        k = d + 4
        for _ in range(int.from_bytes(frame[s + 4 : s + 6], "big")):
            length = int.from_bytes(frame[k : k + 2], "big")
            if length < 2 or k + length > end:
                raise ValueError("subset length")
            yield j, k, frame[k : k + length]
            k += length
        if end - k not in (0, 1):
            raise ValueError("padding")


def raw_records(folder, wanted):
    result = {}
    for day, sha in DAYS.items():
        path = folder / (day + ".tar.gz")
        if digest(path) != sha:
            raise ValueError("daily digest")
        with tarfile.open(path, "r:gz") as archive:
            for hour in ("00", "06", "12", "18"):
                cycle = day + hour
                if cycle not in wanted:
                    continue
                name = f"gdas.adpsfc.t{hour}z.{day}.bufr"
                (member,) = [x for x in archive if x.name == name and x.isfile()]
                data = archive.extractfile(member).read()
                for num, (j, k, raw) in enumerate(subsets(data)):
                    if num in wanted[cycle]:
                        result[cycle, num] = j, k, raw
    if len(result) != sum(map(len, wanted.values())):
        raise ValueError("missing raw GDAS record")
    return result


def code(text):
    return int.from_bytes(text.encode("ascii").ljust(6, b" "), "big")


def run(folder, root, review, locked, policy, out):
    _, gd = load(root, review)
    observations = checked(locked / "21.json", SCORES)
    pairs = checked(policy / "21.json", POLICY)
    predictions = checked(locked / "predictions.json", PIN)
    primary = []
    alternatives = []
    for stamp, suffix in [*GAPS.items(), ("202612161700", "CCA")]:
        (group,) = [g for g in predictions if (g["stamp"], g["suffix"]) == (stamp, suffix)]
        assert_ids = [v["sid"] for v in gd[stamp, suffix]]
        if group["projected"] != assert_ids:
            raise ValueError("projection order")
        for record in gd[stamp, suffix]:
            primary.append((record, record["quartet"], None, None))
        if suffix == "CCA":
            (option,) = [c for c in group["options"] if c["selected"]]
            for obs in observations:
                if obs["stamp"] == stamp and obs["status"] == "different":
                    (alt,) = [v for v in option["predictions"] if v["sid"] == obs["sid"]]
                    if alt["values"] != obs["obs"]:
                        raise ValueError("alternative miss")
                    alternatives.append((option["roster"], alt, obs))
    for r in observations:
        if r["status"] in ("exact", "different"):
            (station,) = [v for v in gd[r["stamp"], GAPS[r["stamp"]]] if v["num"] == r["record"] and v["sid"] == r["donor"]]
            if station["quartet"] != r["values"]:
                raise ValueError("donor values changed")
    for r in pairs:
        if r["preference"] != "----":
            (item,) = [v for v in gd[r["stamp"], r["suffix"]] if v["sid"] == r["sid"]]
            primary.append((item, item["quartet"], r["sid"], r["delay"]))
    wanted = defaultdict(set)
    for record, _, _, _ in primary:
        wanted[record["cycle"]].add(record["num"])
    raw = raw_records(folder, wanted)
    out.mkdir()
    lines = ["import GdasEvidence", "open GdasEvidence", "set_option maxHeartbeats 4000000"]
    records = []
    for item, q, target, delay in primary:
        cycle, num = item["cycle"], item["num"]
        offset, within, data = raw[cycle, num]
        stamp = item["stamp"]
        time = [int(stamp[:4]), *(int(stamp[j : j + 2]) for j in (4, 6, 8, 10))]
        receipt = [item[k] for k in ("ry", "rm", "rd", "hr", "mi")]
        suffix = code(item["bbb"]) if item["bbb"] != "-" else 0
        seq = int.from_bytes(item["seq"].encode("ascii").ljust(4, b" "), "big")
        extra = f" ∧ delay {time} {receipt} {delay} = true" if delay is not None else ""
        lines.append(f"-- {stamp} {item['bbb']} target {target} GDAS {cycle} record {num}")
        lines.append(
            f"example : verify 0x{data.hex()} {len(data)} {max(0, item['sid'])} {seq} {time} {receipt} {code(stamp[6:])} "
            f"{suffix} {vector(q)} = true{extra} := by decide +kernel"
        )
        records.append(
            dict(
                cycle=cycle,
                num=num,
                offset=offset,
                within=within,
                sha=hashlib.sha256(data).hexdigest(),
                station=item["sid"],
                target=target,
                stamp=stamp,
                receipt=receipt,
                suffix=item["bbb"],
                values=q,
            )
        )
    for roster, alt, obs in alternatives:
        lines.append(
            f"example : CorrectionEvidence.routed {roster} {alt['sid']} {alt['donor']} {alt['position']} {alt['origin']} = true ∧ "
            f"{vector(alt['values'])} = {vector(obs['obs'])} := by decide +kernel"
        )
    proof = out / "GdasCases.lean"
    proof.write_text("\n".join(lines) + "\n")
    write(out / "records.json", dict(days=DAYS, records=records, proof=digest(proof)))
    print(len(records), "witnesses")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
