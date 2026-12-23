"""Generate Lean witnesses from the independent bit reader and neutral census."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from .falsify import digest, frozen_report, scale

CHALLENGES = {86971: ("1613", "1615", "1617"), 86695: ("1904", "1907", "1910")}


def bits(data, start, width):
    end = start + width
    if start < 0 or end > len(data) * 8:
        raise ValueError("outside message")
    return f"{int.from_bytes(data[start // 8 : (end + 7) // 8], 'big')} {-end % 8}"


def packet(root, b):
    blob = (root / "inputs" / b["file"]).read_bytes()
    j = b["offset"]
    msg = blob[j : j + int.from_bytes(blob[j + 4 : j + 7], "big")]
    if hashlib.sha256(msg).hexdigest() != b["sha"] or b["status"] != "match":
        raise ValueError("bit evidence")
    return msg


def quartet(root, b, j):
    if b["version"] != 33:
        raise ValueError("expected table 33")
    data = packet(root, b)
    loc = b["bit_offsets"][j]
    fields = [("temperature", 16), ("windSpeed", 12), ("windDirection", 9), ("pressure", 14)]
    return "(quartet " + " ".join(f"(extract {bits(data, loc[n], width)} {width})" for n, width in fields) + ")"


def brazil(root, bits_by_sha, row, proof):
    target = row["sid"]
    obs = row["obs"]
    frames = row["frames"]
    (multi,) = [r for r in frames if r["n"] > 1]
    b = bits_by_sha[multi["sha"]]
    j = multi["origin"] - 1
    i = multi["pos"] - 1
    ids = [r[0] for r in b["rows"]]
    if not all(len(r[3]) == 2 for r in b["rows"]) or ids[i] != target or j * 2 != i or None in obs:
        raise ValueError("unexpected challenge structure")
    v = "[" + ",".join(f"some ({n} : Int)" for n in obs) + "]"
    q = quartet(root, b, j)
    msg = packet(root, b)

    def sid(ix):
        return bits(msg, b["bit_offsets"][ix]["sid"], 17)

    proof.append(f"-- {target} {row['stamp']} {b['sha']}")
    proof.append(
        f"example : station {sid(i)} {target} = true ∧ station {sid(j)} {ids[j]} = true"
        f" ∧ WorldSigma.donorIndex {i + 1} = {j} ∧ {q}[0]? ≠ {v}[0]? := by decide +kernel"
    )
    candidates = [q]
    if target == 86695:
        (correction,) = [r for r in frames if r["n"] == 1]
        c = bits_by_sha[correction["sha"]]
        if c["rows"][0][:2] != [target, row["stamp"]]:
            raise ValueError("correction target")
        high = quartet(root, c, 0)
        candidates.append(high)
        proof.append(f"-- correction {c['sha']}")
        proof.append(f"example : overlay {q} {high} = {v} ∧ {q} ≠ {v} ∧ {high} ≠ {v} := by decide +kernel")
    proof.append(f"example : [{','.join(candidates)}].contains {v} = false := by decide +kernel")
    return sum(list(scale(cell)) == obs for r in frames for s in bits_by_sha[r["sha"]]["rows"] for cell in s[3])


def verified_rows(census, report, ed):
    path = census / (ed + ".jsonl")
    if digest(path) != report["census_sha256"][ed]:
        raise ValueError("census digest mismatch")
    rows = list(map(json.loads, path.read_text().splitlines()))
    if len(rows) != report[ed]["join/available"] or len({(r["sid"], r["stamp"]) for r in rows}) != len(rows):
        raise ValueError("incomplete or duplicate census")
    return rows


def precedence(root, by_sha, row):
    (multi,) = [r for r in row["frames"] if r["n"] > 1]
    (high,) = [r for r in row["frames"] if r["n"] == 1]
    if high["header"] != multi["header"] + " CCD" or (multi["pos"], multi["origin"], multi["donor"]) != (203, 102, 81831):
        raise ValueError("unexpected policy comparison")
    a, b = by_sha[multi["sha"]], by_sha[high["sha"]]
    if a["rows"][202][:2] != b["rows"][0][:2] or b["rows"][0][:2] != [86695, row["stamp"]]:
        raise ValueError("target")
    v = "[" + ",".join(f"some ({n} : Int)" for n in row["obs"]) + "]"
    return quartet(root, a, 101), quartet(root, b, 0), v


def generate(root, raw, replay, census, out):
    report = frozen_report(census)
    if digest(replay) != "449d73243f8101e8ce36165fc98ed85f40d140ebff4ddff22d874d0a7fcc2a47":
        raise ValueError("unexpected bit replay")
    expected = {f["sha"]: f for f in map(json.loads, raw.read_text().splitlines())}
    by_sha = {b["sha"]: b for b in map(json.loads, replay.read_text().splitlines())}
    if expected.keys() != by_sha.keys() or digest(raw) != report["raw"]:
        raise ValueError("frame set")
    for sha, b in by_sha.items():
        if b["status"] != "match" or expected[sha]["rows"] != b["rows"]:
            raise ValueError("independent decode disagreement")
    proof = ["import Source412Evidence", "open Source412Evidence SigmaIndependent", "set_option maxRecDepth 8192"]
    counts = Counter()
    challenges = {(sid, "202612" + hour + "00") for sid, hours in CHALLENGES.items() for hour in hours}
    policy = {}
    for ed in ("18", "21"):
        for row in verified_rows(census, report, ed):
            if ed == "21" and row["sid"] == 86695 and row["stamp"] in ("202612190400", "202612190500"):
                policy[row["stamp"]] = precedence(root, by_sha, row)
            if ed == "21" and (row["sid"], row["stamp"]) in challenges:
                challenges.remove((row["sid"], row["stamp"]))
                hits = brazil(root, by_sha, row, proof)
                counts["challenges"] += 1
                counts["no_whole_cell"] += hits == 0
            w, d = row["obs"][1:3]
            if w is None or d is None:
                continue
            for r in row["frames"]:
                if r["code"] != 9:
                    continue
                b = by_sha[r["sha"]]
                j = r["origin"] - 1
                i = r["pos"] - 1
                donor = b["rows"][j]
                if donor[2] != 9 or b["rows"][i][:2] != [row["sid"], row["stamp"]] or r["occ"] != 2:
                    raise ValueError("address")
                predicted = scale(donor[3][1])[1:3]
                if None in predicted:
                    counts["incomplete"] += 1
                    continue
                widths = [len(s[3]) for s in b["rows"]]
                msg = packet(root, b)
                loc = b["bit_offsets"][j]
                if loc["direction2"] != loc["stat"] + 20 or loc["speed2"] != loc["stat"] + 29:
                    raise ValueError("statistic offset")
                arg = bits(msg, loc["stat"], 70)
                match = predicted == (w, d)
                counts[f"{ed}/wind/{match}"] += 1
                proof.append(f"-- {ed} {b['sha']} {i + 1} {row['sid']} {row['stamp']}")
                proof.append(
                    f"example : address {widths} {i + 1} {j} = true ∧ packed {arg} {predicted[0]} {predicted[1]} = true"
                    f" ∧ packed {arg} {w} {d} = {str(match).lower()} := by decide +kernel"
                )
    if challenges:
        raise ValueError("missing challenge")
    a, b, v = policy["202612190400"]
    c, d, u = policy["202612190500"]
    proof.append("-- 86695: a fixed choice of whether to overlay available CCD fields across both hours fails.")
    proof.append(
        f"example : ∀ useCCD : Bool, ¬ ((if useCCD then overlay {a} {b} else {a}) = {v} ∧ "
        f"(if useCCD then overlay {c} {d} else {c}) = {u}) := by decide +kernel"
    )
    proof.append(f"example : {c} = {u} ∧ overlay {c} {d} ≠ {u} := by decide +kernel")
    if counts["challenges"] != 6:
        raise ValueError(counts)
    with out.open("x") as f:
        f.write("\n".join(proof) + "\n")
    print(counts)


if __name__ == "__main__":
    generate(*map(Path, sys.argv[1:]))
