/-!
IMERG accumulation checker (single file; built as `titanskies_imerg`).

Stdin format (one query per line), all values scaled integers sharing a
common positive denominator chosen by the Python bridge
(`ingest/imerg/lean.py`, via `ingest.verification.core.common_denominator`):

Daily:
  `IMERG1 <scale> <lo> <hi> <n> <x1> ... <xn>`
  SAT iff `lo <= x1 + ... + xn <= hi` (scaled).  The bridge sends the 48
  half-hourly precipitation rates of one cell scaled by a common
  denominator together with the scaled endpoints of the daily value's
  float32 rounding interval.  Because each rate applies for 0.5 hours,
  the bridge scales the endpoints by twice the values' scale, so this
  test decides half the rate sum against the daily interval.

Monthly:
  `IMONTH1 <scale> <sumDailyScaled> <lo> <hi>`
  SAT iff the scaled achievable interval `[sumDailyScaled / 5, 3 * sumDailyScaled]`
  intersects `[lo, hi]`, i.e. iff `lo <= 3 * sumDailyScaled` and
  `sumDailyScaled <= 5 * hi` (division by 5 is never performed).  `[lo, hi]`
  is the scaled float32 rounding interval of the published monthly value;
  the bridge sends the scaled sum of the published daily values.  A zero
  sum reduces to `lo <= 0 <= hi`, the "monthly rounds to 0" edge.

Output per line: `SAT`, `UNSAT`, `UNKNOWN`, or `error`.

`UNKNOWN` / `error` rules:
- `UNKNOWN` when an `IMERG1` line carries no values (`n = 0`): there is
  nothing to sum and a missing cell is unavailable, never zero-filled.
  (The Python bridge never sends such a line; it raises instead.)
- `error` for anything malformed: an unknown prefix, a wrong token count,
  a non-integer token, a non-positive scale, `lo > hi`, a negative token
  count, for `IMERG1` a value count differing from `n`, and for `IMONTH1`
  a negative scaled daily sum.  Malformed input is never coerced to a verdict.

This checker decides one concrete scaled-integer claim per line.  It does
not prove anything about NASA's software or about rainfall accuracy.
-/

def sumInts : List Int → Int
  | [] => 0
  | x :: xs => x + sumInts xs

/-- Daily verdict: SAT iff the scaled sum lies in the closed scaled interval. -/
def verdictDaily (scale lo hi : Int) (xs : List Int) : String :=
  if scale ≤ 0 then "error"
  else if hi < lo then "error"
  else if xs.isEmpty then "UNKNOWN"
  else if lo ≤ sumInts xs && sumInts xs ≤ hi then "SAT"
  else "UNSAT"

/-- Monthly verdict: SAT iff `[sum/5, 3*sum]` (scaled) intersects `[lo, hi]`. -/
def verdictMonthly (scale sumDaily lo hi : Int) : String :=
  if scale ≤ 0 then "error"
  else if hi < lo then "error"
  else if sumDaily < 0 then "error"
  else if lo ≤ 3 * sumDaily && sumDaily ≤ 5 * hi then "SAT"
  else "UNSAT"

def verdict (tokens : List String) : String :=
  match tokens with
  | "IMERG1" :: scaleS :: loS :: hiS :: nS :: rest => Id.run do
      let parsed := rest.mapM String.toInt?
      let scale := scaleS.toInt?
      let lo := loS.toInt?
      let hi := hiS.toInt?
      let n := nS.toNat?
      match scale, lo, hi, n, parsed with
      | some scaleV, some loV, some hiV, some nV, some xs =>
          if xs.length != nV then return "error"
          return verdictDaily scaleV loV hiV xs
      | _, _, _, _, _ => return "error"
  | "IMONTH1" :: scaleS :: sumS :: loS :: hiS :: [] => Id.run do
      match scaleS.toInt?, sumS.toInt?, loS.toInt?, hiS.toInt? with
      | some scaleV, some sumV, some loV, some hiV => return verdictMonthly scaleV sumV loV hiV
      | _, _, _, _ => return "error"
  | _ => "error"

def main : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let tokens := line.trimAscii.toString.splitOn " " |>.filter (fun t => !t.isEmpty)
    stdout.putStrLn (verdict tokens)

theorem verdictDaily_in_interval :
    verdictDaily 16777216 16777215 16777217 [16777216, 0] = "SAT" := by decide

theorem verdictDaily_above_interval :
    verdictDaily 1 0 1 [2] = "UNSAT" := by decide

theorem verdictDaily_empty_unknown :
    verdictDaily 1 0 1 [] = "UNKNOWN" := by decide

theorem verdictMonthly_lower_edge :
    verdictMonthly 1 10 2 2 = "SAT" := by decide

theorem verdictMonthly_upper_edge :
    verdictMonthly 1 10 30 30 = "SAT" := by decide

theorem verdictMonthly_below :
    verdictMonthly 1 10 0 1 = "UNSAT" := by decide

theorem verdictMonthly_zero_sum :
    verdictMonthly 1 0 (-1) 0 = "SAT" := by decide
