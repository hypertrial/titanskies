/-- GOES-19 ABI RRQPE checker (contract v2: counts + maximum).

    Stdin format (one query per line), all integers, built by
    `ingest/rrqpe/lean.py`:

    `RRQPE2 <n> <successfulComputed> <successfulStored> <rainComputed>
     <rainStored> <maxPresent> <maxDN> <D> <storedMaxDN_S> <tolMaxLo_S>
     <tolMaxHi_S>`

    `n` is the count of good pixels with rate < 100 mm/h. `maxPresent`
    is 1 iff `n > 0` and a stored maximum exists; when it is 0 the
    max fields are ignored placeholders (the bridge sends maxDN = -1,
    D = 1, storedMax_S = 0, tolerances 0). All `*_S` values are DN-unit
    quantities multiplied by the positive common scale `D` (stored
    maximum converted from mm/h by the exact packing scale; tolerances
    are one full packing step plus one float32 ulp, in DN units).
    Output per line is `SAT`, `UNSAT`, `UNKNOWN`, or `error`:

    - `SAT` iff both counts match exactly and the DN-space maximum
      lies within its asymmetric tolerances of the stored maximum;
    - `UNSAT` iff either count mismatches (exact, no tolerance) or,
      with a present maximum, the maximum lies outside its envelope;
    - `UNKNOWN` iff both counts match but the maximum is not decidable
      (`n == 0` or `maxPresent == 0`) — the empty case mirrors the
      Python bridge returning UNKNOWN for an empty subset;
    - `error` on malformed lines (wrong tag/arity, non-integer fields,
      negative counts, `maxPresent` not in {0, 1}, negative tolerances,
      `D <= 0`, present maximum with `maxDN < 0`, or `n == 0` with
      `maxPresent == 1`).

    Counts take precedence over UNKNOWN (UNSAT dominates), matching
    the Python verdict aggregation. Minimum/mean/standard-deviation
    are diagnostic-only under contract v2 and are not sent to Lean. -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "RRQPE2" :: nS :: succCompS :: succStoredS :: rainCompS :: rainStoredS
      :: presentS :: maxS :: dS :: smaxS :: tmaxLoS :: tmaxHiS :: [] => Id.run do
      let parsed := [nS, succCompS, succStoredS, rainCompS, rainStoredS, presentS,
        maxS, dS, smaxS, tmaxLoS, tmaxHiS].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let n := xs[0]!
        let succComp := xs[1]!
        let succStored := xs[2]!
        let rainComp := xs[3]!
        let rainStored := xs[4]!
        let maxPresent := xs[5]!
        let maxDN := xs[6]!
        let d := xs[7]!
        let smax := xs[8]!
        let tmaxLo := xs[9]!
        let tmaxHi := xs[10]!
        if n < 0 || succComp < 0 || succStored < 0 || rainComp < 0 || rainStored < 0
            || (maxPresent != 0 && maxPresent != 1) || d <= 0
            || tmaxLo < 0 || tmaxHi < 0
            || (maxPresent == 1 && maxDN < 0)
            || (n == 0 && maxPresent == 1) then
          return "error"
        let countsOk := succComp == succStored && rainComp == rainStored
        if !countsOk then return "UNSAT"
        if n == 0 || maxPresent == 0 then return "UNKNOWN"
        let maxOk := smax - tmaxLo ≤ maxDN * d && maxDN * d ≤ smax + tmaxHi
        if maxOk then return "SAT"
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
