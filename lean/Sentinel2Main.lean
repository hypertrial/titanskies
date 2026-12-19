/-- Sentinel-2 L2A SCL percentage checker.

    Stdin format (one query per line), all integers, built by
    `ingest/sentinel2/lean.py`:

    `SCL1 <valid> <D> <tolS> <c2> ... <c11> <r2S> ... <r11S>`

    where `cN` are SCL class pixel counts (classes 2–11), `rNS` are the
    reported percentages scaled by the positive common denominator `D`,
    and `tolS` is the tolerance (half the last printed decimal) scaled by
    `D`. Output per line is `SAT`, `UNSAT`, `UNKNOWN`, or `error`:

    - `UNKNOWN` if `valid == 0`;
    - `SAT` iff for every class `|100*cN*D - rNS*valid| <= tolS*valid`;
    - `UNSAT` otherwise;
    - `error` on malformed lines (wrong tag/arity, non-integer or
      negative fields, `D <= 0`).

    Exact integer arithmetic; the denominator (valid = SCL pixels
    excluding classes 0 and 1, Sen2Cor ≥ 2.12) is computed by the Python
    bridge. -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "SCL1" :: validS :: dS :: tolS
      :: c2S :: c3S :: c4S :: c5S :: c6S :: c7S :: c8S :: c9S :: c10S :: c11S
      :: r2S :: r3S :: r4S :: r5S :: r6S :: r7S :: r8S :: r9S :: r10S :: r11S :: [] => Id.run do
      let parsed := [validS, dS, tolS, c2S, c3S, c4S, c5S, c6S, c7S, c8S, c9S, c10S, c11S,
        r2S, r3S, r4S, r5S, r6S, r7S, r8S, r9S, r10S, r11S].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let valid := xs[0]!
        let d := xs[1]!
        let tol := xs[2]!
        let counts := xs.drop 3 |>.take 10
        let reported := xs.drop 13
        if valid < 0 || d <= 0 || tol < 0 || counts.any (· < 0) || reported.any (· < 0) then
          return "error"
        if valid == 0 then return "UNKNOWN"
        let ok := (List.range 10).all fun i =>
          (100 * counts[i]! * d - reported[i]! * valid).natAbs ≤ tol * valid
        if ok then return "SAT"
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
