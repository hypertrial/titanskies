/-- GOES-19 ABI RRQPE moments checker (DN-space sufficient statistics).

    Stdin format (one query per line), all integers, built by
    `ingest/rrqpe/lean.py`:

    `RRQPE1 <n> <sumDN> <sumsqDN> <minDN> <maxDN> <D>
     <storedMinDN_S> <storedMaxDN_S> <storedMeanDN_S>
     <tolMinLo_S> <tolMinHi_S> <tolMaxLo_S> <tolMaxHi_S>
     <tolMeanLo_S> <tolMeanHi_S> <stdLoDN_S> <stdHiDN_S>`

    All `*_S` values are DN-unit quantities multiplied by the positive
    common scale `D` (stored statistics converted from mm/h by the exact
    packing scale). Lo/hi tolerances are equal (one full packing step plus
    one float32 ulp, in DN units) and are carried as explicit pairs.
    Output per line is `SAT`, `UNSAT`, `UNKNOWN`, or `error`:

    - `UNKNOWN` if `n == 0` (no moments subset pixels);
    - `SAT` iff the DN-space minimum, maximum, and mean each lie within
      their asymmetric tolerances of the stored values, and the stored
      standard deviation interval contains the population standard
      deviation `sqrt(n*sumSq - sum^2)/n` or the sample standard
      deviation `sqrt((n*sumSq - sum^2)/(n*(n-1)))`;
    - `UNSAT` otherwise;
    - `error` on malformed lines (wrong tag/arity, non-integer fields,
      negative counts/tolerances, `D <= 0`, `minDN > maxDN`).

    All comparisons are exact integer arithmetic (squared forms for the
    standard deviation, avoiding division and square roots). -/
def verdict (tokens : List String) : String :=
  match tokens with
  | "RRQPE1" :: nS :: sumS :: sumsqS :: minS :: maxS :: dS
      :: sminS :: smaxS :: smeanS :: tminLoS :: tminHiS :: tmaxLoS :: tmaxHiS
      :: tmeanLoS :: tmeanHiS :: sloS :: shiS :: [] => Id.run do
      let parsed := [nS, sumS, sumsqS, minS, maxS, dS, sminS, smaxS, smeanS, tminLoS,
        tminHiS, tmaxLoS, tmaxHiS, tmeanLoS, tmeanHiS, sloS, shiS].mapM String.toInt?
      match parsed with
      | none => return "error"
      | some xs =>
        let n := xs[0]!
        let sumDN := xs[1]!
        let sumsqDN := xs[2]!
        let minDN := xs[3]!
        let maxDN := xs[4]!
        let d := xs[5]!
        let smin := xs[6]!
        let smax := xs[7]!
        let smean := xs[8]!
        let tminLo := xs[9]!
        let tminHi := xs[10]!
        let tmaxLo := xs[11]!
        let tmaxHi := xs[12]!
        let tmeanLo := xs[13]!
        let tmeanHi := xs[14]!
        let slo := xs[15]!
        let shi := xs[16]!
        if n < 0 || sumDN < 0 || sumsqDN < 0 || minDN < 0 || maxDN < 0 || d <= 0
            || tminLo < 0 || tminHi < 0 || tmaxLo < 0 || tmaxHi < 0
            || tmeanLo < 0 || tmeanHi < 0 || slo < 0 || shi < slo || minDN > maxDN then
          return "error"
        if n == 0 then return "UNKNOWN"
        let meanOk := smean * n - tmeanLo * n ≤ sumDN * d && sumDN * d ≤ smean * n + tmeanHi * n
        let minOk := smin - tminLo ≤ minDN * d && minDN * d ≤ smin + tminHi
        let maxOk := smax - tmaxLo ≤ maxDN * d && maxDN * d ≤ smax + tmaxHi
        let a := n * sumsqDN - sumDN * sumDN
        let popOk := slo * slo * n * n ≤ a * d * d && a * d * d ≤ shi * shi * n * n
        let sampOk := (1 < n) && (slo * slo * (n * (n - 1)) ≤ a * d * d) && (a * d * d ≤ shi * shi * (n * (n - 1)))
        if meanOk && minOk && maxOk && (popOk || sampOk) then return "SAT"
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
