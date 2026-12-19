/-- Landsat Collection 2 cloud-cover feasibility checker.

    Stdin format (one query per line), all integers, built by
    `ingest/landsat/lean.py`:

    `LANDSAT1 <usable> <clear> <reportedScaled> <tolScaled> <scale>`

    where `reportedScaled = reported * scale` and `tolScaled = tolerance * scale`
    for the shared positive `scale`. Output per line is `SAT`, `UNSAT`,
    `UNKNOWN`, or `error`:

    - `UNKNOWN` if `usable == 0` (the clear percentage is undefined);
    - `SAT` iff `|clear * 100 * scale - reportedScaled * usable| <= tolScaled * usable`;
    - `UNSAT` otherwise;
    - `error` on a malformed line (wrong tag or arity, non-integer fields,
      negative `usable`/`clear`/`tolScaled`, or non-positive `scale`).

    The comparison is exact integer arithmetic, mirroring
    `ingest.landsat.checker.check_cloud_cover`: the fraction of usable
    pixels with the clear bit set, as a percentage, must lie in the
    closed interval `[reported - tolerance, reported + tolerance]`.

    A second query form decides the QA_RADSAT reserved-bit discipline
    (USGS LSDS-1619 v6 Table 6-4; reserved bits 7, 9, 10, 12-15 must be 0):

    `RADSAT1 <total> <reservedNonzero>`

    Output `SAT` iff `reservedNonzero == 0`, `UNSAT` otherwise,
    `UNKNOWN` if `total == 0`, and `error` on malformed lines
    (negative fields or `reservedNonzero > total`). -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "LANDSAT1" :: usableS :: clearS :: reportedS :: tolS :: scaleS :: [] => Id.run do
      let parsed := [usableS, clearS, reportedS, tolS, scaleS].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let usable := xs[0]!
        let clear := xs[1]!
        let reportedScaled := xs[2]!
        let tolScaled := xs[3]!
        let scale := xs[4]!
        if usable < 0 || clear < 0 || tolScaled < 0 || scale <= 0 then return "error"
        if usable == 0 then return "UNKNOWN"
        let lhs := (clear * 100 * scale - reportedScaled * usable).natAbs
        if (lhs : Int) ≤ tolScaled * usable then return "SAT"
        return "UNSAT"
  | "RADSAT1" :: totalS :: reservedS :: [] => Id.run do
      let parsed := [totalS, reservedS].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let total := xs[0]!
        let reserved := xs[1]!
        if total < 0 || reserved < 0 || reserved > total then return "error"
        if total == 0 then return "UNKNOWN"
        if reserved == 0 then return "SAT"
        return "UNSAT"
  | _ => "error"

def main : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let tokens := line.trimAscii.toString.splitOn " " |>.filter (fun t => !t.isEmpty)
    stdout.putStrLn (verdict tokens)
