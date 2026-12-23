import Source412Evidence

namespace CorrectionEvidence
open Source412Evidence

abbrev Vector4 := List (Option Int)

/-- The three counts distinguish possible replay, correction-first replay and
    whether the two whole versions each fail. Missing input is never zero. -/
def check (a b v : Vector4) : Bool × Bool × Bool :=
  (overlay a b == v || overlay b a == v, overlay a b == v, a != v && b != v)

theorem replay_iff (a b v : Vector4) :
    (check a b v).1 = true ↔ ∃ prefer : Bool, (if prefer then overlay a b else overlay b a) = v := by
  simp [check, Bool.exists_bool, or_comm]

/-- Low bit first in temperature, speed, direction, pressure order. -/
def availability (v : Vector4) : Nat :=
  v.foldr (fun x mask => 2 * mask + if x.isSome then 1 else 0) 0

example : availability [some 0, none, none, some (-1)] = 9 := by decide
example : availability [some 0, some 1, some 2, some 3] = 15 := by decide

/-- Every deterministic rule that sees the same features must make the
    same choice, even if its choices on other feature vectors are arbitrary. -/
theorem incompatible {α : Type} (x y : α) (same : x = y)
    (a b u c d v : Option Int) (hu : a = u ∧ b ≠ u) (hv : c ≠ v ∧ d = v) :
    ¬ ∃ policy : α → Bool,
       (if policy x then b else a) = u ∧ (if policy y then d else c) = v := by
  subst y
  rintro ⟨p,h,k⟩
  cases e : p x
  · exact hv.1 (by simpa [e] using k)
  · exact hu.2 (by simpa [e] using h)

/-- A positive, odd target slot in a uniform double-occurrence template. -/
def routed (ids : List Nat) (target donor i j : Nat) : Bool :=
  decide (0 < j ∧ i = 2*j-1 ∧ 0 < target ∧ 0 < donor ∧
          ids[i-1]? = some target ∧ ids[j-1]? = some donor)

theorem routed_primary (ids : List Nat) (target donor i j : Nat)
    (h : routed ids target donor i j = true) :
    Primary (List.replicate (j-1) 2) j i := by
  simp only [routed, decide_eq_true_eq] at h
  refine ⟨?_, ?_, ?_⟩
  · intro x hx
    exact Or.inr (List.mem_replicate.mp hx).2
  · simp only [List.length_replicate]
    omega
  · simp only [List.sum_replicate_nat]
    omega

example : routed [1,2,3] 3 2 3 2 = true := by decide
example : routed [1,2,3] 2 1 2 1 = false := by decide
end CorrectionEvidence

namespace CorrectionEvidence

/-- Either block 86 is absent or neither local number is present. No
    assumption about within-message pairing of the descriptors is needed. -/
def excludesBrazil (blocks numbers : List Nat) : Bool :=
  !(blocks.contains 86) || (!(numbers.contains 695) && !(numbers.contains 971))

theorem excludesBrazil_sound (blocks numbers : List Nat)
    (h : excludesBrazil blocks numbers = true) (b n : Nat)
    (hb : b ∈ blocks) (hn : n ∈ numbers) (hn' : n < 1000) :
    b*1000+n ≠ 86695 ∧ b*1000+n ≠ 86971 := by
  by_cases he : b = 86
  · subst b
    have hex : 695 ∉ numbers ∧ 971 ∉ numbers := by simp [excludesBrazil,hb] at h; exact h
    have h₁ : n ≠ 695 := fun e => hex.1 (e ▸ hn)
    have h₂ : n ≠ 971 := fun e => hex.2 (e ▸ hn)
    omega
  · omega

example : excludesBrazil [86] [111,695] = false := by decide
example : excludesBrazil [86] [111,971] = false := by decide
example : excludesBrazil [85,87] [695,971] = true := by decide

end CorrectionEvidence

namespace CorrectionEvidence
open Source412Evidence

/-- Only numerically observed fields constrain a partial publication. -/
def agrees (v p : Vector4) : Bool :=
  v.length == 4 && p.length == 4 &&
    (v.zip p).all (fun (x,y) => x.isNone || x == y)

abbrev Versions := Vector4 × Vector4 × Vector4

def fits (xs : List Versions) (useCorrection fill : Bool) : Bool :=
  xs.all fun (a,b,v) =>
    agrees v (if useCorrection then (if fill then overlay a b else b)
              else (if fill then overlay b a else a))

theorem shared_precedence (xs : List Versions)
    (h : fits xs false true || fits xs true true) :
    ∃ choice : Bool, ∀ record ∈ xs, agrees record.2.2
      (if choice then overlay record.1 record.2.1 else overlay record.2.1 record.1) = true := by
  simp only [Bool.or_eq_true, fits, List.all_eq_true] at h
  rcases h with h | h
  · exact ⟨false,h⟩
  · exact ⟨true,h⟩

/-- Discarding the entire correction or letting it override every available
    original field both fail for this pair of frames. -/
theorem no_drop_or_override (xs : List Versions)
    (a : fits xs false false = false) (b : fits xs true true = false) :
    ∀ accept : Bool, fits xs accept accept = false := by
  rintro (_|_) <;> assumption

end CorrectionEvidence

open CorrectionEvidence
namespace CorrectionEvidence.Pilot

abbrev Pair := Nat × Nat × Vector4 × Vector4

def differs (r : Pair) : Bool := r.2.2.1 != r.2.2.2

def separates (score : Nat → Nat → Vector4 → Bool) (r : Pair) : Bool :=
  score r.1 r.2.1 r.2.2.1 != score r.1 r.2.1 r.2.2.2

theorem upper (rs : List Pair) (score : Nat → Nat → Vector4 → Bool) :
    (rs.filter (separates score)).length ≤ (rs.filter differs).length := by
  induction rs with
  | nil => exact Nat.le_refl 0
  | cons r rs ih =>
    by_cases h : r.2.2.1 = r.2.2.2
    · simpa [List.filter_cons, separates, differs, h] using ih
    · rw [List.filter_cons, List.filter_cons]
      have hd : differs r = true := by simp [differs,h]
      rw [ite_eq_left hd]
      split <;> simp only [List.length_cons] <;> omega

end CorrectionEvidence.Pilot
