/-- GOES-19 GLM-L2-LCFA hierarchy checker.

    Stdin format (one query per line), all integers, built by
    `ingest/glm/lean.py`:

    `GLM1 <events> <groups> <flashes> <scalarEvents> <scalarGroups>
     <scalarFlashes> <uniqueEvents> <uniqueGroups> <uniqueFlashes>
     <danglingEventParents> <orphanGroups> <danglingGroupParents>
     <unusedFlashes>`

    Output per line is `SAT`, `UNSAT`, or `error`:

    - `SAT` iff scalar counts equal array lengths, all ID arrays are
      unique, and there are no dangling parents, orphan groups, or unused
      flashes (an all-zero file is vacuously SAT);
    - `UNSAT` otherwise;
    - `error` on a malformed line (wrong tag/arity, non-integer fields,
      negative counts, or uniqueness above the corresponding length).

    The counts are exact integers computed by the Python reader; this
    checker decides the same aggregate hierarchy claim. It does not decide
    packed energies, which are diagnostic-only. -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "GLM1" :: eS :: gS :: fS :: seS :: sgS :: sfS :: ueS :: ugS :: ufS
      :: depS :: ogS :: dgpS :: uf2S :: [] => Id.run do
      let parsed := [eS, gS, fS, seS, sgS, sfS, ueS, ugS, ufS, depS, ogS, dgpS, uf2S].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let e := xs[0]!
        let g := xs[1]!
        let f := xs[2]!
        let se := xs[3]!
        let sg := xs[4]!
        let sf := xs[5]!
        let ue := xs[6]!
        let ug := xs[7]!
        let uf := xs[8]!
        let dep := xs[9]!
        let og := xs[10]!
        let dgp := xs[11]!
        let ufl := xs[12]!
        if e < 0 || g < 0 || f < 0 || se < 0 || sg < 0 || sf < 0
            || ue < 0 || ug < 0 || uf < 0 || dep < 0 || og < 0 || dgp < 0 || ufl < 0 then
          return "error"
        if ue > e || ug > g || uf > f then return "error"
        if se == e && sg == g && sf == f && ue == e && ug == g && uf == f
            && dep == 0 && og == 0 && dgp == 0 && ufl == 0 then
          return "SAT"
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
