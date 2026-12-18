/-
  VIIRS 375 m active-fire count + FRP-sum checker (single file, Init only).

  Stdin format (one query per line), built by `ingest/viirs/lean.py`:

    VIIRS1 <empty 0/1> <hasRepCounts 0/1> <hasRepFrp 0/1> <k>
      <maskCount_1 ... maskCount_k>
      <recordCount_1 ... recordCount_k>
      <reportedCount_1 ... reportedCount_k>
      <frpAllScaled frpActiveScaled reportedLoScaled reportedHiScaled>

  Counts are exact integers (one pair per active mask class, in order).
  The FRP values are exact Fractions scaled by a common denominator; the
  reported bounds are the reported sum plus or minus its half-ulp allowance.
  `empty=1` is the empty marker: no active-fire pixels/records, missing
  fields, unpinned index base, out-of-bounds records, or nonfinite FRP.

  Output per line: `SAT` iff every per-class count equality holds, the two
  scaled FRP sums are equal, and any reported counts / reported-sum
  interval agree; `UNSAT` otherwise; `UNKNOWN` on the empty marker;
  `error` on malformed lines.
-/

/-- Element-wise equality over two count lists of equal length. -/
def countsEq : List Int → List Int → Bool
  | [], [] => true
  | a :: as, b :: bs => (a == b) && countsEq as bs
  | _, _ => false

def decide (empty hasRepCounts hasRepFrp : Bool)
    (maskCounts recordCounts reportedCounts : List Int)
    (frpAll frpActive repLo repHi : Int) : String :=
  if maskCounts.length != recordCounts.length || maskCounts.length != reportedCounts.length then
    "error"
  else if empty then
    "UNKNOWN"
  else if !countsEq maskCounts recordCounts then
    "UNSAT"
  else if hasRepCounts && !countsEq maskCounts reportedCounts then
    "UNSAT"
  else if frpAll != frpActive then
    "UNSAT"
  else if hasRepFrp && !(repLo ≤ frpAll && frpAll ≤ repHi) then
    "UNSAT"
  else
    "SAT"

theorem decide_feasible :
    decide false false false [2, 1, 0] [2, 1, 0] [0, 0, 0] 30 30 0 0 = "SAT" := by decide

theorem decide_count_mismatch :
    decide false false false [2, 1, 0] [1, 1, 0] [0, 0, 0] 30 30 0 0 = "UNSAT" := by decide

theorem decide_frp_mismatch :
    decide false false false [2, 1, 0] [2, 1, 0] [0, 0, 0] 30 25 0 0 = "UNSAT" := by decide

theorem decide_empty_unknown :
    decide true false false [0, 0, 0] [0, 0, 0] [0, 0, 0] 0 0 0 0 = "UNKNOWN" := by decide

/--Split a count block of length `k` off the front of `xs`. -/
def takeCounts (k : Nat) (xs : List Int) : List Int × List Int :=
  (xs.take k, xs.drop k)

def verdict (tokens : List String) : String :=
  match tokens with
  | "VIIRS1" :: emptyS :: hasRepCountsS :: hasRepFrpS :: kS :: rest => Id.run do
      let ints ← pure (rest.mapM String.toInt?)
      match ints with
      | none => return "error"
      | some xs =>
        match kS.toNat? with
        | none => return "error"
        | some k =>
          if emptyS != "0" && emptyS != "1" then return "error"
          if hasRepCountsS != "0" && hasRepCountsS != "1" then return "error"
          if hasRepFrpS != "0" && hasRepFrpS != "1" then return "error"
          if xs.length != 3 * k + 4 then return "error"
          let (maskCounts, rest1) := takeCounts k xs
          let (recordCounts, rest2) := takeCounts k rest1
          let (reportedCounts, rest3) := takeCounts k rest2
          -- Counts must be non-negative; FRP scaled values may be any integer.
          if maskCounts.any (fun v => v < 0) || recordCounts.any (fun v => v < 0)
              || reportedCounts.any (fun v => v < 0) then
            return "error"
          match rest3 with
          | [frpAll, frpActive, repLo, repHi] =>
            return decide (emptyS == "1") (hasRepCountsS == "1") (hasRepFrpS == "1")
              maskCounts recordCounts reportedCounts frpAll frpActive repLo repHi
          | _ => return "error"
  | _ => "error"

def main : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let tokens := line.trimAscii.toString.splitOn " " |>.filter (fun t => !t.isEmpty)
    stdout.putStrLn (verdict tokens)
