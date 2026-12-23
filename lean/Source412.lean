import Lean

/-! Conditional certificates over finite indexed reports. All comparisons use
integer thousandths in published units. The upstream index remains trusted. -/
namespace Source412

-- Raw tags are period in hours, or -1 temperature, -2 speed, -3 pressure.
def convert (tag raw : Int) : Int :=
  if tag = -1 then (raw - 27315) * 10 else raw * 100

theorem temperature (r : Int) : convert (-1) r + 273150 = r * 10 := by
  simp [convert]
  omega

theorem tenth (tag r : Int) (h : tag ≠ -1) : convert tag r = r * 100 := by
  simp [convert,h]

def eligible (tag : Int) (p : Int × Int) : Bool :=
  decide (p.1 = tag ∧ 0 ≤ p.2)

def amounts (tag : Int) (ps : List (Int × Int)) : List Int :=
  (ps.filter (eligible tag)).map fun p => convert tag p.2

theorem complete (tag v : Int) (ps : List (Int × Int)) :
    v ∈ amounts tag ps ↔ ∃ p ∈ ps, (p.1 = tag ∧ 0 ≤ p.2) ∧ convert tag p.2 = v := by
  simp [amounts, eligible, and_assoc]

theorem multiplicity (tag : Int) (xs ys : List (Int × Int)) :
    amounts tag (xs ++ ys) = amounts tag xs ++ amounts tag ys := by
  simp [amounts]

def outcome (published : Int) : List Int → Nat
  | [] => 0
  | v :: vs => if vs.all (· == v) then (if v = published then 1 else 2) else 3

theorem agreement (p : Int) (xs : List Int) :
    outcome p xs = 1 ↔ xs ≠ [] ∧ ∀ x ∈ xs, x = p := by
  cases xs with
  | nil => simp [outcome]
  | cons v vs =>
    by_cases h : v = p
    · subst v; simp [outcome]
    · simp [outcome,h]; split <;> simp

theorem disagreement (p : Int) (v : Int) (vs : List Int) :
    outcome p (v::vs) = 2 ↔ v ≠ p ∧ ∀ x ∈ vs, x = v := by
  by_cases h : v = p <;> simp [outcome,h] <;> split <;> simp_all

theorem ambiguous (p v : Int) (vs : List Int) :
    outcome p (v::vs) = 3 ↔ ∃ x ∈ vs, x ≠ v := by
  by_cases h : v = p <;> simp [outcome,h] <;> split <;> simp_all

def pairs : List Int → Option (List (Int × Int))
  | [] => some []
  | a::b::xs => (pairs xs).map ((a,b) :: ·)
  | _ => none

theorem parse_roundtrip (xs : List (Int × Int)) :
    pairs (xs.flatMap fun p => [p.1,p.2]) = some xs := by
  induction xs with
  | nil => rfl
  | cons a xs ih => simp [pairs,ih]

theorem parse_sound (tokens : List Int) (xs : List (Int × Int)) (h : pairs tokens = some xs) :
    xs.flatMap (fun p => [p.1,p.2]) = tokens := by
  induction tokens using pairs.induct generalizing xs with
  | case1 => simp [pairs] at h; simp [h]
  | case2 a b rest ih =>
    simp [pairs] at h
    obtain ⟨ys,hy,rfl⟩ := h
    simp [ih ys hy]
  | case3 => simp [pairs] at h

theorem absent (tag p : Int) (ps : List (Int × Int)) :
    outcome p (amounts tag ps) = 0 ↔ ¬ ∃ x ∈ ps, x.1 = tag ∧ 0 ≤ x.2 := by
  have aux (xs : List Int) : outcome p xs = 0 ↔ xs = [] := by
    cases xs with
    | nil => simp [outcome]
    | cons v vs => simp [outcome]; by_cases h : v = p <;> simp [h] <;> split <;> simp
  rw [aux]
  simp [amounts, eligible, List.filter_eq_nil_iff]

theorem bounded (tag lower upper : Int) (ps : List (Int × Int)) :
    (∀ v ∈ amounts tag ps, lower ≤ v ∧ v ≤ upper) ↔
    ∀ x ∈ ps, x.1 = tag → 0 ≤ x.2 →
      lower ≤ convert tag x.2 ∧ convert tag x.2 ≤ upper := by
  simp [amounts, eligible]
  constructor
  · intro h a b hab ha hb; exact h _ a b hab ha hb rfl
  · intro h v a b hab ha hb hv; subst v; exact h a b hab ha hb

def verify (tag p code : Int) (ps : List (Int × Int)) : Bool :=
  decide (code = Int.ofNat (outcome p (amounts tag ps)))

theorem verify_iff (tag p code : Int) (ps : List (Int × Int)) :
    verify tag p code ps = true ↔ code = Int.ofNat (outcome p (amounts tag ps)) := by
  simp [verify]

end Source412

def main : IO Unit := do
  let input ← IO.getStdin
  let mut count := 0
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let some (tag::p::code::rest) := (line.trimAscii.toString.splitOn " ").mapM String.toInt?
      | throw (IO.userError s!"bad tokens after {count}")
    let some ps := Source412.pairs rest | throw (IO.userError "incomplete pair")
    unless Source412.verify tag p code ps do throw (IO.userError s!"wrong verdict after {count}")
    count := count + 1
  if count == 0 then throw (IO.userError "empty batch")
  IO.println count
