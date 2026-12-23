"""Generate kernel-checked raw witnesses outside the repository. No native_decide."""

import csv
import hashlib
import subprocess
from pathlib import Path

T = Path("../titanskies-data/trace412")


def generate():
    data = (T / "ebum.bin").read_bytes()
    with (T / "notices.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["org"] == "EBUM"]
    if len(data) != len(rows) * 399:
        raise ValueError("EBUM length")
    seq = [data[i * 399 : (i + 1) * 399] for i, r in enumerate(rows) if r["stamp"] == "202612171800" and r["sid"] in ("6438", "6455")]
    packets = {hashlib.sha256(b).hexdigest(): b for b in seq}
    (line,) = [s for s in (T / "original.psv").read_text().splitlines() if s.startswith("BEM00006455|") and "|2026-12-17T18:00:00|" in s]
    target = T / "TraceWitness.lean"
    with target.open("w") as out:
        print("import Trace412\nopen Trace412\nset_option maxRecDepth 8192\nset_option maxHeartbeats 8000000", file=out)
        for sid, digest, vals in [
            (6455, "b19ee6521a670e1078a316b5d4110a984d7a7cf4c20dc54d1ffac98b403b79c7", [8450, 3500, 980900]),
            (6438, "f9e5b5e5076159cd5e8bfb6c85da165e22c0a8be45748da2b1ce180f801011cd", [6250, 2000, 1009300]),
        ]:
            print(f"def raw{sid} : ByteArray := ⟨#{list(packets[digest])}⟩", file=out)
            print(
                f"theorem report{sid} : decode raw{sid} = some ((18,{sid}),([some {vals[0]},some {vals[1]},some {vals[2]}],"
                f"[none,none,none])) := by decide +kernel\n#print axioms report{sid}",
                file=out,
            )
        print(
            """def field : List Nat → Nat → List Nat
  | [], _ => []
  | c::cs, i => if c = 124 then
      if i = 0 then [] else field cs (i-1)
    else if i = 0 then c :: field cs 0 else field cs i
""",
            file=out,
        )
        print(f"def stationLine : List Nat := {list(line.encode())}", file=out)
        cells = {
            0: "BEM00006455",
            2: "2026-12-17T18:00:00",
            11: "6.25",
            17: "7.92",
            23: "1009.3",
            29: "1009.3",
            35: "108",
            41: "2.0",
            59: "112",
        }
        for pos in [11, 17, 23, 29, 35, 41, 59]:
            for n, v in enumerate(["D" if pos == 59 else "", "3" if pos == 59 else "", "FM94_1", "412", "WMO-06455"], 1):
                cells[pos + n] = v
        facts = [f"field stationLine {i} = {list(v.encode())}" for i, v in cells.items()]
        print("theorem belgiumLine : " + " ∧\n ".join(facts) + " := by decide +kernel\n#print axioms belgiumLine", file=out)
        print(
            """theorem controls : cell raw6455 1116 16 27315 10 = some 7920 ∧
  cell raw6455 1002 14 0 100 = some 1009300 ∧
  cell raw6438 2110 9 0 1000 = some 108000 ∧
  humidity 6250 7920 112 ∧ roster[6]? = some 6455 ∧ roster[6/2]? = some 6438 := by decide +kernel
#print axioms controls""",
            file=out,
        )
    subprocess.run(["lake", "env", "lean", target.resolve()], cwd="lean", check=True)


if __name__ == "__main__":
    generate()
