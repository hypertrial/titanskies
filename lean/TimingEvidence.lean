import CorrectionEvidence

namespace TimingEvidence
open CorrectionEvidence

/-- A deadline is a deterministic function of its supplied clock. -/
theorem equal_clock_conflict (clock : Nat) (choose : Nat → Bool)
    (a b : List Versions)
    (aOriginal : fits a false true = true)
    (aCorrection : fits a true true = false)
    (bOriginal : fits b false true = false)
    (bCorrection : fits b true true = true) :
    ¬ (fits a (choose clock) true = true ∧ fits b (choose clock) true = true) := by
  cases h : choose clock <;> simp_all

/-- Supplied decoded values; numeric compatibility ignores unavailable outputs. -/
def five : List Versions :=
  [([some 26400, some 500, some 48000, some 984900],
    [some 25700, none, none, some 947400],
    [some 26400, some 500, some 48000, some 984900])]
def noon : List Versions :=
  [([some 31300, some 6300, some 108000, some 987200],
    [some 30800, none, none, some 949500],
    [some 30800, none, none, some 949500])]

example : fits five false true = true := by decide
example : fits five true true = false := by decide
example : fits noon false true = false := by decide
example : fits noon true true = true := by decide

/-- Both witness delays are supplied as 95 minutes. This does not exclude
    rules that also use observation hour, absolute time, or other information. -/
theorem witness_conflict (choose : Nat → Bool) :
    ¬ (fits five (choose 95) true = true ∧ fits noon (choose 95) true = true) := by
  exact equal_clock_conflict 95 choose five noon (by decide) (by decide) (by decide) (by decide)

/-- In a single hour, an early-correction deadline can select delay 36 and
    reject delays 50, 66 and 95; the reverse direction cannot fit both 36 and 50. -/
theorem same_hour_reverse_impossible (t : Nat) :
    ¬ (36 > t ∧ 50 ≤ t) := by omega
example : 36 ≤ 36 ∧ 36 < 50 ∧ 36 < 66 ∧ 36 < 95 := by decide
end TimingEvidence

namespace TimingEvidence

/-- Each bucket contains all informative pairs sharing one proxy delay.
    True denotes a correction preference. -/
abbrev Bucket := Nat × List Bool

def score (policy : Nat → Bool) : List Bucket → Nat
  | [] => 0
  | (delay, votes) :: rest => votes.count (policy delay) + score policy rest

def ceiling : List Bucket → Nat
  | [] => 0
  | (_, votes) :: rest => max (votes.count true) (votes.count false) + ceiling rest

theorem bounded (rows : List Bucket) (policy : Nat → Bool) : score policy rows ≤ ceiling rows := by
  induction rows with
  | nil => exact Nat.le_refl 0
  | cons r rs ih =>
    obtain ⟨delay,votes⟩ := r
    simp only [score,ceiling]
    apply Nat.add_le_add _ ih
    cases policy delay
    · exact Nat.le_max_right _ _
    · exact Nat.le_max_left _ _

end TimingEvidence
