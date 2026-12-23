"""Generate kernel proofs locally from the exact selected bytes and PSV line."""

import csv
import subprocess
from pathlib import Path

A = Path("../titanskies-data/station-audit")
if __name__ == "__main__":
    with (A / "packet.csv").open() as stream:
        index = next(i for i, row in enumerate(stream) if row.startswith("26,422,2026,7,1,0,0,"))
    coords = list(csv.reader((A / "packet.tsv").open(), delimiter="\t"))
    with (A / "18_GHCNh_LGM00026544_2026.psv").open() as stream:
        (line,) = [r.strip() for r in stream if "|2026-07-01T00:00:00|" in r]
    if '"' in line or "\\" in line:
        raise ValueError("unexpected literal")
    target = A / "Witness.lean"
    with target.open("w") as out, (A / "packet.bin").open("rb") as stream:
        print("import StationAudit", file=out)
        print(
            """def cell : List Nat → Nat → List Nat
  | [], _ => []
  | c::cs, i => if c = 124 then
      if i = 0 then [] else cell cs (i-1)
    else if i = 0 then c :: cell cs 0 else cell cs i
""",
            file=out,
        )
        print("set_option maxRecDepth 8192\nset_option maxHeartbeats 8000000", file=out)
        for tag, i in [("localReport", 4), ("alternate", 2)]:
            _, _, _, start, size = coords[index + i]
            stream.seek(int(start))
            b = stream.read(int(size))
            print(f"def {tag} : ByteArray := ⟨#{list(b)}⟩", file=out)
        print(f"def station : List Nat := {list(line.encode())}", file=out)
        cells = {0: "LGM00026544", 2: "2026-07-01T00:00:00", 11: "15.0", 23: "996.6", 29: "1020.5", 41: "1.9"}
        for start in [11, 23, 29, 41]:
            for delta, value in enumerate(["", "", "FM94_1", "412", "WMO-26544"], 1):
                cells[start + delta] = value
        statement = " ∧\n ".join(f"cell station {i} = {list(s.encode())}" for i, s in cells.items())
        print(f"theorem stationFile : {statement} := by decide +kernel", file=out)
        print(
            """theorem localRecord : Audit.fields localReport =
    some [26,544,2026,7,1,0,0,28555,4,100870,102050] := by decide +kernel
theorem alternateRecord : Audit.fields alternate =
    some [26,346,2026,7,1,0,0,28815,19,99660,102020] := by decide +kernel
def natural : List Nat → Nat
 | [] => 0
 | x::xs => (x-48) * 10^xs.length + natural xs

def tenths (i : Nat) : Int :=
  natural ((cell station i).filter (fun x => x != 46))

def agrees (b : ByteArray) : Bool :=
  match Audit.fields b with
  | some [_,_,_,_,_,_,_,t,w,p,_] =>
    t - 27315 == 10 * tenths 11 && w == tenths 41 && p == 10 * tenths 23
  | _ => false

theorem correspondence :
    agrees alternate = true ∧ agrees localReport = false ∧
    Audit.fields localReport = some [26,544,2026,7,1,0,0,28555,4,100870,10 * tenths 29] ∧
    10 * tenths 11 > 28555 - 27315 + 10 ∧ tenths 41 > 4 + 1 ∧
    10 * tenths 23 + 10 < 100870 := by decide +kernel
#print axioms correspondence
#print axioms stationFile
#print axioms localRecord
#print axioms alternateRecord""",
            file=out,
        )
    subprocess.run(["lake", "env", "lean", target.resolve()], cwd="lean", check=True)
