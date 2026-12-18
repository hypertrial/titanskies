namespace Titanskies

/-- Sum of lower (or upper) bounds of a non-empty interval list. -/
def sumLo : List (Int × Int) → Int
  | [] => 0
  | (lo, _) :: xs => lo + sumLo xs

def sumHi : List (Int × Int) → Int
  | [] => 0
  | (_, hi) :: xs => hi + sumHi xs

def allValid : List (Int × Int) → Bool
  | [] => true
  | (lo, hi) :: xs => lo ≤ hi && allValid xs

/-- Clip every interval to [minBand.low, maxBand.high] (open ends when a band is absent). -/
def clip (hasMin hasMax : Bool) (minV minT maxV maxT : Int) :
    List (Int × Int) → List (Int × Int)
  | [] => []
  | (lo, hi) :: xs =>
      let clo := if hasMin then max lo (minV - minT) else lo
      let chi := if hasMax then min hi (maxV + maxT) else hi
      (clo, chi) :: clip hasMin hasMax minV minT maxV maxT xs

def anyEmpty : List (Int × Int) → Bool
  | [] => false
  | (lo, hi) :: xs => (hi < lo) || anyEmpty xs

def intersects (bandLo bandHi : Int) : List (Int × Int) → Bool
  | [] => false
  | (lo, hi) :: xs => (lo ≤ bandHi && bandLo ≤ hi) || intersects bandLo bandHi xs

/-- Decide the aggregate-relaxation feasibility claim for one quantity, in scaled integers.

    Mirrors `check_quantity_consistency` with `max_witness_pairs = 0` (the aggregate
    reduction): clip-empty or a missing minimum/maximum witness is infeasible; the true
    minimum/maximum must lie in the global extremum intervals intersected with their
    claimed bands, with minimum ≤ maximum; the true sum must lie in the clipped sum
    interval and in the claimed mean band times the count; for a single pixel the
    minimum, maximum and sum all coincide. This is the aggregate relaxation, not the
    exact witness-pair/per-pixel problem. -/
def decide (n : Nat) (hasMin hasMax hasMean : Bool)
    (intervals : List (Int × Int))
    (minV minT maxV maxT meanV meanT : Int) : String :=
  if intervals.length != n then "error"
  else if !allValid intervals then "error"
  else if n == 0 then
    if hasMin || hasMax || hasMean then "UNSAT" else "SAT"
  else if !hasMin && !hasMax && !hasMean then "UNKNOWN"
  else
    let clipped := clip hasMin hasMax minV minT maxV maxT intervals
    if anyEmpty clipped then "UNSAT"
    else if hasMin && !intersects (minV - minT) (minV + minT) clipped then "UNSAT"
    else if hasMax && !intersects (maxV - maxT) (maxV + maxT) clipped then "UNSAT"
    else
      -- Global extremum intervals, intersected with claimed bands when present.
      let gMinLo := intervals.foldl (fun acc p => min acc p.1) (intervals.head!.1)
      let gMinHi := intervals.foldl (fun acc p => min acc p.2) (intervals.head!.2)
      let gMaxLo := intervals.foldl (fun acc p => max acc p.1) (intervals.head!.1)
      let gMaxHi := intervals.foldl (fun acc p => max acc p.2) (intervals.head!.2)
      let mnLo := if hasMin then max gMinLo (minV - minT) else gMinLo
      let mnHi := if hasMin then min gMinHi (minV + minT) else gMinHi
      let mxLo := if hasMax then max gMaxLo (maxV - maxT) else gMaxLo
      let mxHi := if hasMax then min gMaxHi (maxV + maxT) else gMaxHi
      -- Total: original sum interval ∩ clipped sum interval ∩ mean band × count.
      let tLo0 := sumLo intervals
      let tHi0 := sumHi intervals
      let tLo1 := max tLo0 (sumLo clipped)
      let tHi1 := min tHi0 (sumHi clipped)
      let tLo := if hasMean then max tLo1 ((meanV - meanT) * (n : Int)) else tLo1
      let tHi := if hasMean then min tHi1 ((meanV + meanT) * (n : Int)) else tHi1
      if mnHi < mnLo || mxHi < mxLo || tHi < tLo then "UNSAT"
      else if n == 1 then
        let lo := max mnLo (max mxLo tLo)
        let hi := min mnHi (min mxHi tHi)
        if hi < lo then "UNSAT" else "SAT"
      else if mnLo ≤ mxHi then "SAT"
      else "UNSAT"

theorem decide_singleton_feasible :
    decide 1 true true true [(65, 66)] 65 1 65 1 65 1 = "SAT" := by decide

theorem decide_singleton_infeasible :
    decide 1 true true true [(65, 66)] 0 0 65 1 65 1 = "UNSAT" := by decide

theorem decide_empty_with_claim :
    decide 0 true false false [] 0 0 0 0 0 0 = "UNSAT" := by decide

end Titanskies
