"""Produce local kernel-reducible checks of eight paired raw examples."""

import json
import subprocess
import tarfile

from world_witness import OUT, D


def packets():
    with tarfile.open(D / "radius/raw/20260401.tar.gz") as archive:
        for name in sorted(archive.getnames()):
            if not name.startswith("gdas.adpsfc.") or not name.endswith(".bufr"):
                continue
            b = archive.extractfile(name).read()
            pos = 0
            while (i := b.find(b"BUFR", pos)) >= 0:
                pos = i + int.from_bytes(b[i + 4 : i + 7], "big")
                if pos <= i or b[pos - 4 : pos] != b"7777":
                    raise ValueError(name)
                h = i + 8 + int.from_bytes(b[i + 8 : i + 11], "big")
                if b[i + 15] & 128:
                    h += int.from_bytes(b[h : h + 3], "big")
                end = h + int.from_bytes(b[h : h + 3], "big")
                if b[i + 17] != 101 or b"\xf3\x33" not in b[h + 7 : end]:
                    continue
                at = end + 4
                for _ in range(int.from_bytes(b[h + 4 : h + 6], "big")):
                    n = int.from_bytes(b[at : at + 2], "big")
                    if n < 6 or at + n > pos - 4:
                        raise ValueError("boundary")
                    yield b[at : at + n]
                    at += n


HEADER = """import StationAudit
set_option maxRecDepth 8192
set_option maxHeartbeats 8000000
def cell : List Nat → Nat → List Nat
  | [], _ => []
  | c::cs, i => if c = 124 then
      if i = 0 then [] else cell cs (i-1)
    else if i = 0 then c :: cell cs 0 else cell cs i

def natural : List Nat → Nat
 | [] => 0
 | x::xs => (x-48) * 10^xs.length + natural xs

def milli (xs : List Nat) : Nat :=
  natural (xs.filter (fun x => x != 46)) * 10^(4-(xs.dropWhile (fun x => x != 46)).length)

def same (s : List Nat) (b : ByteArray) : Bool :=
  match Audit.decode b with
  | none => false
  | some r => r.t == (milli (cell s 11) : Int) && r.w == (milli (cell s 41) : Int) &&
    r.p == (milli (cell s 23) : Int)
"""


def main():
    cases = json.loads((OUT / "rows.json").read_text())
    wanted = {r[k] for r in cases for k in ("ordinal", "donor_ord")}
    raw = {i: x for i, x in enumerate(packets()) if i in wanted}
    path = OUT / "WorldWitness.lean"
    with path.open("w") as out:
        print(HEADER, file=out)
        for i, r in enumerate(cases):
            tag = r["station"] + str(i)
            row = r["line"].split("|")
            values = ["", "", "FM94_1", "412", "WMO-" + r["sid"]]
            clauses = []
            for j in [11, 23, 41]:
                if row[j + 1 : j + 6] != values or not row[j].replace(".", "", 1).isdigit() or row[j].count(".") != 1:
                    raise ValueError(tag)
            print(f"def s{i} : List Nat := {list(r['line'].encode())}", file=out)
            for j in [0, 2, *range(11, 17), *range(23, 29), *range(41, 47)]:
                clauses.append(f"cell s{i} {j} = {list(row[j].encode())}")
            for name, key, sid in [("local", "ordinal", int(r["sid"])), ("other", "donor_ord", r["donor"])]:
                label = f"{name}Bytes{i}"
                print(f"def {label} : ByteArray := ⟨#{list(raw[r[key]])}⟩", file=out)
                clauses.append(f"(Audit.decode {label}).map Audit.Obs.id = some {sid}")
                clauses.append(f"(Audit.fields {label}).map (fun xs => (xs.drop 2).take 5) = some [2026,4,1,{int(r['stamp'][8:10])},0]")
            clauses.extend([f"same s{i} localBytes{i} = false", f"same s{i} otherBytes{i} = {str(r['result'] == 'hit').lower()}"])
            print(f"theorem check{tag} : " + " ∧\n ".join(clauses) + f" := by decide +kernel\n#print axioms check{tag}", file=out)
    subprocess.run(["lake", "env", "lean", path.resolve()], cwd="lean", check=True)


if __name__ == "__main__":
    main()
