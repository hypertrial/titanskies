import Source412Evidence

/-! Checks apply to supplied byte slices, offsets, subset widths and published
values. BUFR descriptor traversal, input selection and table provenance are not
proved here. Code 008023 value 9 is interpreted externally as sample SD. -/
namespace WindEvidence
open SigmaIndependent Source412Evidence

def rawPair (s sp d dp : Nat) : Option (Int × Int) :=
  let w := extract s sp 12
  let v := extract d dp 9
  if w < 4095 ∧ v < 511 then some ((w : Int) * 100, (v : Int) * 1000) else none

def collisionCount (xs : List (Option (Int × Int))) (p : Int × Int) : Nat :=
  (xs.filter (· == some p)).length

theorem no_primary (xs : List (Option (Int × Int))) (p : Int × Int)
    (h : collisionCount xs p = 0) : some p ∉ xs := by
  simp [collisionCount, List.length_eq_zero_iff] at h
  intro hm
  exact h _ hm rfl
end WindEvidence

example : WindEvidence.rawPair 10 0 90 0 = some (1000, 90000) := by decide
example : WindEvidence.rawPair 4095 0 90 0 = none := by decide
example : WindEvidence.collisionCount [some (1000, 90000), none, some (1000, 90000)] (1000, 90000) = 2 := by decide
