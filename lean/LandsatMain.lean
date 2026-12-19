/-- Landsat Collection 2 QA_RADSAT reserved-bit checker (contract v2).

    Stdin format (one query per line), all integers, built by
    `ingest/landsat/lean.py`:

    `RADSAT1 <total> <reservedNonzero>`

    Output `SAT` iff `reservedNonzero == 0`, `UNSAT` otherwise,
    `UNKNOWN` if `total == 0`, and `error` on malformed lines
    (negative fields or `reservedNonzero > total`). This decides the
    QA_RADSAT reserved-bit discipline (USGS LSDS-1619 v6 Table 6-4;
    reserved bits 7, 9, 10, 12-15 must be 0).

    The v1 `LANDSAT1` cloud-cover verdict line is retired under
    contract v2 (`landsat-qa-v2`): the MTL `CLOUD_COVER` percentage
    and the QA_PIXEL clear-bit fraction are different quantities, so
    the comparison is diagnostic-only in Python and is never sent to
    Lean. A `LANDSAT1` line falls through to `error`. -/
def verdict (tokens : List String) : String :=
  match tokens with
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
