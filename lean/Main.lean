import Titanskies

/-- Stdin format (one query per line), all values scaled integers sharing a common
    denominator chosen by the Python bridge (see `docs/lean.md`):

    `FIRE1 <n> <hasMin 0/1> <hasMax 0/1> <hasMean 0/1> <lo1 hi1 ... lon hin>
     <minValue minTolerance maxValue maxTolerance meanValue meanTolerance>`

    Values for absent statistics are sent as `0 0` and ignored.
    Output per line: `SAT`, `UNSAT`, `UNKNOWN`, or `error`. -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "FIRE1" :: nS :: hasMinS :: hasMaxS :: hasMeanS :: rest => Id.run do
      let ints ← pure (rest.mapM String.toInt?)
      match ints with
      | none => return "error"
      | some xs =>
        let nOpt := nS.toNat?
        match nOpt with
        | none => return "error"
        | some n =>
          if hasMinS != "0" && hasMinS != "1" then return "error"
          if hasMaxS != "0" && hasMaxS != "1" then return "error"
          if hasMeanS != "0" && hasMeanS != "1" then return "error"
          if xs.length != 2 * n + 6 then return "error"
          let intervals := (List.range n).map fun i => (xs[2 * i]!, xs[2 * i + 1]!)
          let s := xs.drop (2 * n)
          return Titanskies.decide n (hasMinS == "1") (hasMaxS == "1") (hasMeanS == "1")
            intervals s[0]! s[1]! s[2]! s[3]! s[4]! s[5]!
  | _ => "error"

def main : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let tokens := line.trimAscii.toString.splitOn " " |>.filter (fun t => !t.isEmpty)
    stdout.putStrLn (verdict tokens)
