import Std

/-! Inclusive scaled-integer intervals. The checker enumerates witness indices; all arithmetic, including sums, is unbounded `Int`. -/
namespace ExactFire

abbrev Interval := Int × Int

def constrain (ml mh xl xh : Int) (i j k : Nat) (p : Interval) : Interval :=
  let lo := max ml p.1
  let hi := min xh p.2
  (if k == j then max lo xl else lo, if k == i then min hi mh else hi)

/-- A constrained value is exactly a raw value within the global bounds,
with the designated minimum and maximum witness inequalities. -/
theorem constrain_iff (ml mh xl xh : Int) (i j k : Nat) (p : Interval) (v : Int) :
    (constrain ml mh xl xh i j k p).1 ≤ v ∧ v ≤ (constrain ml mh xl xh i j k p).2 ↔
    p.1 ≤ v ∧ v ≤ p.2 ∧ ml ≤ v ∧ v ≤ xh ∧
      (k = i → v ≤ mh) ∧ (k = j → xl ≤ v) := by
  simp only [constrain]
  split <;> split <;> simp_all <;> omega

def lows (xs : List Interval) : Int := (xs.map Prod.fst).sum
def highs (xs : List Interval) : Int := (xs.map Prod.snd).sum

def candidate (xs : List Interval) (ml mh xl xh sl sh : Int) (i j : Nat) : Prop :=
  ml ≤ mh ∧ xl ≤ xh ∧ sl ≤ sh ∧ i < xs.length ∧ j < xs.length ∧
  let ys := xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p)
  (∀ p ∈ ys, p.1 ≤ p.2) ∧ lows ys ≤ sh ∧ sl ≤ highs ys

instance (xs : List Interval) (ml mh xl xh sl sh : Int) (i j : Nat) : Decidable (candidate xs ml mh xl xh sl sh i j) := by
  unfold candidate; infer_instance

def minPossible (ml mh xh : Int) (p : Interval) : Prop :=
  max ml p.1 ≤ min (min xh p.2) mh

def maxPossible (ml xl xh : Int) (p : Interval) : Prop :=
  max (max ml p.1) xl ≤ min xh p.2

instance (ml mh xh : Int) (p : Interval) : Decidable (minPossible ml mh xh p) := by
  unfold minPossible; infer_instance
instance (ml xl xh : Int) (p : Interval) : Decidable (maxPossible ml xl xh p) := by
  unfold maxPossible; infer_instance

theorem candidate_possible (xs : List Interval) (ml mh xl xh sl sh : Int)
    (i j : Nat) (hi : i < xs.length) (hj : j < xs.length)
    (h : candidate xs ml mh xl xh sl sh i j) :
    minPossible ml mh xh xs[i] ∧ maxPossible ml xl xh xs[j] := by
  have hv := h.2.2.2.2.2.1
  have hmi : constrain ml mh xl xh i j i xs[i] ∈
      xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p) := by
    apply List.mem_map.mpr
    refine ⟨(xs[i], i), ?_, rfl⟩
    have hp := List.getElem_mem (l := xs.zipIdx) (n := i) (by simpa using hi)
    simpa using hp
  have hmj : constrain ml mh xl xh i j j xs[j] ∈
      xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p) := by
    apply List.mem_map.mpr
    refine ⟨(xs[j], j), ?_, rfl⟩
    have hp := List.getElem_mem (l := xs.zipIdx) (n := j) (by simpa using hj)
    simpa using hp
  have hvi := hv _ hmi
  have hvj := hv _ hmj
  simp only [constrain] at hvi hvj
  unfold minPossible maxPossible
  split at hvi <;> split at hvj <;> simp_all <;> omega

def minIndex (xs : Array Interval) (ml mh xh : Int) (i : Nat) : Bool :=
  match xs[i]? with
  | some p => decide (minPossible ml mh xh p)
  | none => false

def maxIndex (xs : Array Interval) (ml xl xh : Int) (i : Nat) : Bool :=
  match xs[i]? with
  | some p => decide (maxPossible ml xl xh p)
  | none => false

def feasible (xs : List Interval) (ml mh xl xh sl sh : Int) : Bool :=
  let pixels := xs.toArray
  let mins := (List.range xs.length).filter (minIndex pixels ml mh xh)
  let maxs := (List.range xs.length).filter (maxIndex pixels ml xl xh)
  mins.any fun i => maxs.any fun j => decide (candidate xs ml mh xl xh sl sh i j)

theorem feasible_iff (xs : List Interval) (ml mh xl xh sl sh : Int) :
    feasible xs ml mh xl xh sl sh = true ↔
    ∃ i ∈ List.range xs.length, ∃ j ∈ List.range xs.length,
      candidate xs ml mh xl xh sl sh i j := by
  simp only [feasible, List.any_eq_true, List.mem_filter, decide_eq_true_eq]
  constructor
  · rintro ⟨i, ⟨hi, _⟩, j, ⟨hj, _⟩, hc⟩
    exact ⟨i, hi, j, hj, hc⟩
  · rintro ⟨i, hi, j, hj, hc⟩
    have hi' : i < xs.length := List.mem_range.mp hi
    have hj' : j < xs.length := List.mem_range.mp hj
    have hp := candidate_possible xs ml mh xl xh sl sh i j hi' hj' hc
    refine ⟨i, ⟨hi, ?_⟩, j, ⟨hj, ?_⟩, hc⟩
    · simp [minIndex, List.getElem?_eq_getElem hi', hp.1]
    · simp [maxIndex, List.getElem?_eq_getElem hj', hp.2]

/-- The sum of valid interval lower endpoints cannot exceed their upper endpoints. -/
theorem sum_order (xs : List Interval) (h : ∀ p ∈ xs, p.1 ≤ p.2) :
    lows xs ≤ highs xs := by
  induction xs with
  | nil => simp [lows, highs]
  | cons p ps ih =>
    have hp := h p (by simp)
    have ht : ∀ q ∈ ps, q.1 ≤ q.2 := by
      intro q hq
      exact h q (by simp [hq])
    have := ih ht
    simp only [lows, highs, List.map_cons, List.sum_cons] at *
    omega

/-- A passing witness has an integer sum allowed by both ranges. -/
theorem candidate_sum_exists (xs : List Interval) (ml mh xl xh sl sh : Int)
    (i j : Nat) (h : candidate xs ml mh xl xh sl sh i j) :
    let ys := xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p)
    ∃ total : Int, lows ys ≤ total ∧ total ≤ highs ys ∧ sl ≤ total ∧ total ≤ sh := by
  dsimp only
  unfold candidate at h
  dsimp only at h
  have ho := sum_order _ h.2.2.2.2.2.1
  refine ⟨max (lows (xs.zipIdx.map (fun x => constrain ml mh xl xh i j x.2 x.1))) sl, ?_⟩
  omega

def realization : List Interval → List Int → Prop
  | [], [] => True
  | p :: ps, v :: vs => p.1 ≤ v ∧ v ≤ p.2 ∧ realization ps vs
  | _, _ => False

theorem realize_sum (xs : List Interval) (total : Int)
    (valid : ∀ p ∈ xs, p.1 ≤ p.2)
    (lo : lows xs ≤ total) (hi : total ≤ highs xs) :
    ∃ vs, realization xs vs ∧ vs.sum = total := by
  induction xs generalizing total with
  | nil =>
    simp [lows, highs] at lo hi
    refine ⟨[], trivial, ?_⟩
    simp
    omega
  | cons p ps ih =>
    have hp := valid p (by simp)
    have hv : ∀ q ∈ ps, q.1 ≤ q.2 := by
      intro q hq
      exact valid q (by simp [hq])
    have bounds := sum_order ps hv
    simp only [lows, highs, List.map_cons, List.sum_cons] at lo hi
    let v := max p.1 (total - highs ps)
    have vlow : p.1 ≤ v := by exact Int.le_max_left _ _
    have vhigh : v ≤ p.2 := by
      dsimp [v]
      apply Int.max_le.mpr
      constructor
      · exact hp
      · simp only [highs] at *
        omega
    simp only [lows, highs] at *
    have tailLo : lows ps ≤ total - v := by
      dsimp [v, lows, highs]
      simp only [Int.max_def]
      split <;> omega
    have tailHi : total - v ≤ highs ps := by
      dsimp [v, lows, highs]
      simp only [Int.max_def]
      split <;> omega
    obtain ⟨vs, hvs, hsum⟩ := ih (total - v) hv tailLo tailHi
    refine ⟨v :: vs, ⟨vlow, vhigh, hvs⟩, ?_⟩
    simp only [List.sum_cons, hsum]
    omega

theorem realization_bounds (xs : List Interval) (vs : List Int)
    (h : realization xs vs) : lows xs ≤ vs.sum ∧ vs.sum ≤ highs xs := by
  induction xs generalizing vs with
  | nil =>
    cases vs with
    | nil => simp [lows, highs]
    | cons v vs => simp [realization] at h
  | cons p ps ih =>
    cases vs with
    | nil => simp [realization] at h
    | cons v vs =>
      simp only [realization] at h
      have ht := ih vs h.2.2
      simp only [lows, highs, List.map_cons, List.sum_cons] at *
      omega

theorem realization_valid (xs : List Interval) (vs : List Int)
    (h : realization xs vs) : ∀ p ∈ xs, p.1 ≤ p.2 := by
  induction xs generalizing vs with
  | nil => simp
  | cons p ps ih =>
    cases vs with
    | nil => simp [realization] at h
    | cons v vs =>
      simp only [realization] at h
      intro q hq
      simp only [List.mem_cons] at hq
      rcases hq with rfl | hq
      · omega
      · exact ih vs h.2.2 q hq

theorem candidate_realizable (xs : List Interval) (ml mh xl xh sl sh : Int)
    (i j : Nat) (h : candidate xs ml mh xl xh sl sh i j) :
    let ys := xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p)
    ∃ vs, realization ys vs ∧ sl ≤ vs.sum ∧ vs.sum ≤ sh := by
  obtain ⟨total, hlo, hhi, hsl, hsh⟩ := candidate_sum_exists xs ml mh xl xh sl sh i j h
  have valid := h.2.2.2.2.2.1
  obtain ⟨vs, hv, hs⟩ := realize_sum _ total valid hlo hhi
  exact ⟨vs, hv, by omega, by omega⟩

/-- The witness criterion is equivalent to an actual assignment to every
constrained interval with the required total. `constrain_iff` spells out
its raw/global/witness meaning at each pixel. -/
theorem candidate_iff_realizable (xs : List Interval) (ml mh xl xh sl sh : Int)
    (i j : Nat) : candidate xs ml mh xl xh sl sh i j ↔
    ml ≤ mh ∧ xl ≤ xh ∧ sl ≤ sh ∧ i < xs.length ∧ j < xs.length ∧
    let ys := xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p)
    ∃ vs, realization ys vs ∧ sl ≤ vs.sum ∧ vs.sum ≤ sh := by
  constructor
  · intro h
    exact ⟨h.1, h.2.1, h.2.2.1, h.2.2.2.1, h.2.2.2.2.1,
      candidate_realizable xs ml mh xl xh sl sh i j h⟩
  · intro ⟨hm, hx, hs, hi, hj, vs, hv, hl, hh⟩
    have hb := realization_bounds _ vs hv
    exact ⟨hm, hx, hs, hi, hj, realization_valid _ vs hv, by omega, by omega⟩

/-- Existence of a scaled per-pixel assignment for the executable decision.
The same pixel may witness both extrema. -/
theorem checker_correct (xs : List Interval) (ml mh xl xh sl sh : Int) :
    feasible xs ml mh xl xh sl sh = true ↔
    ∃ i ∈ List.range xs.length, ∃ j ∈ List.range xs.length,
      ml ≤ mh ∧ xl ≤ xh ∧ sl ≤ sh ∧ i < xs.length ∧ j < xs.length ∧
      ∃ vs, realization (xs.zipIdx.map (fun (p,k) => constrain ml mh xl xh i j k p)) vs ∧
        sl ≤ vs.sum ∧ vs.sum ≤ sh := by
  simp only [feasible_iff, candidate_iff_realizable]

def parsePairs : List Int → Option (List Interval)
  | [] => some []
  | a :: b :: rest => (parsePairs rest).map (fun xs => (a,b) :: xs)
  | _ => none

def verdict (tokens : List String) : String :=
  match tokens.mapM String.toInt? with
  | some (ml :: mh :: xl :: xh :: sl :: sh :: rest) =>
    match parsePairs rest with
    | some xs => if feasible xs ml mh xl xh sl sh then "PASS" else "FAIL"
    | none => "ERROR"
  | _ => "ERROR"

end ExactFire

def main : IO Unit := do
  let input ← IO.getStdin
  let output ← IO.getStdout
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let tokens := (line.map (fun c => if c.isWhitespace then ' ' else c)).splitOn " " |>.filter (fun t => !t.isEmpty)
    output.putStrLn (ExactFire.verdict tokens)
