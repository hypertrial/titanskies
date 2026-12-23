import Lean

/-! Arithmetic certificate for a supplied roster and candidate cross-subset
correspondence. This does not identify the upstream production implementation. -/
namespace WorldSigma

def donorIndex (pos : Nat) : Nat := (pos - 1) / 2

/-- Raw values are encoded centikelvin, tenths of metres per second, and
integer degrees; published values are thousandths of the corresponding units. -/
def Valid (n pos target donor code : Nat) (t w d pt pw pd : Int) : Prop :=
  0 < n ∧ 0 < pos ∧ pos ≤ n ∧
  0 < target ∧ target ≤ 99999 ∧ 0 < donor ∧ donor ≤ 99999 ∧
  (pos = 1 ∨ target ≠ donor) ∧
  (if pos % 2 = 0 then code = 9 else code = 0) ∧
  0 ≤ t ∧ t < 65535 ∧ 0 ≤ w ∧ w < 4095 ∧ 0 ≤ d ∧ d < 511 ∧
  pt = (t - 27315) * 10 ∧ pw = w * 100 ∧ pd = d * 1000

instance (n pos target donor code : Nat) (t w d pt pw pd : Int) :
    Decidable (Valid n pos target donor code t w d pt pw pd) := by
  unfold Valid
  infer_instance

def check (n pos target donor code : Nat) (t w d pt pw pd : Int) : Bool :=
  decide (Valid n pos target donor code t w d pt pw pd)

theorem check_correct (n pos target donor code : Nat) (t w d pt pw pd : Int) :
    check n pos target donor code t w d pt pw pd = true ↔
      Valid n pos target donor code t w d pt pw pd := by
  simp [check]

/-- The selected code is determined by the parity of the target position. -/
theorem accepted_code (n pos target donor code : Nat) (t w d pt pw pd : Int)
    (h : check n pos target donor code t w d pt pw pd = true) :
    (pos % 2 = 0 → code = 9) ∧ (pos % 2 = 1 → code = 0) := by
  have v := (check_correct n pos target donor code t w d pt pw pd).mp h
  simp only [Valid] at v
  have hc := v.2.2.2.2.2.2.2.2.1
  constructor
  · intro hp
    simpa [hp] using hc
  · intro hp
    have hn : pos % 2 ≠ 0 := by omega
    simpa [hn] using hc

/-- The zero-based donor index for positions 2k and 2k+1. -/
theorem interleaving (k : Nat) (hk : 0 < k) :
    donorIndex (2*k) = k-1 ∧ donorIndex (2*k+1) = k := by
  unfold donorIndex
  constructor <;> omega

/-- Bind both station IDs to the supplied roster. -/
def row (ids : List Nat) (pos target donor code : Nat) (t w d pt pw pd : Int) : Bool :=
  ids[pos-1]? == some target && ids[donorIndex pos]? == some donor &&
    check ids.length pos target donor code t w d pt pw pd

theorem row_correct (ids : List Nat) (pos target donor code : Nat) (t w d pt pw pd : Int) :
    row ids pos target donor code t w d pt pw pd = true ↔
      ids[pos-1]? = some target ∧ ids[donorIndex pos]? = some donor ∧
        Valid ids.length pos target donor code t w d pt pw pd := by
  simp [row, check_correct, and_assoc]

example : row [26422, 26229, 26346] 2 26229 26422 9 27315 12 180 0 1200 180000 = true := by decide
example : row [26422, 26229, 26346] 3 26346 26229 0 27325 0 0 100 0 0 = true := by decide
example : row [26422, 26229] 2 26229 26422 0 27315 12 180 0 1200 180000 = false := by decide
example : row [26422, 26229] 2 26229 26422 9 65535 12 180 382200 1200 180000 = false := by decide
example : row ((List.range 100).map (· + 1)) 100 100 50 9 27315 12 180 0 1200 180000 = true := by decide
end WorldSigma

namespace WorldSigma

/-- Count actual occurrences before a donor, including mixed-width rosters. -/
def start (widths : List Nat) (j : Nat) := (widths.take j).sum

def WindValid (ids widths : List Nat) (pos target j donor code : Nat) (w d pw pd : Int) : Prop :=
  ids.length = widths.length ∧ target ≠ donor ∧ widths.all (fun v => v == 1 || v == 2) = true ∧ pos > 0 ∧ target > 0 ∧ donor > 0 ∧
  ids[pos-1]? = some target ∧ ids[j]? = some donor ∧ widths[j]? = some 2 ∧
  start widths j + 2 = pos ∧ code = 9 ∧
  0 ≤ w ∧ w < 4095 ∧ 0 ≤ d ∧ d < 511 ∧ pw = w*100 ∧ pd = d*1000

instance (ids widths : List Nat) (pos target j donor code : Nat) (w d pw pd : Int) :
    Decidable (WindValid ids widths pos target j donor code w d pw pd) := by
  unfold WindValid
  infer_instance

theorem wind_index (ids widths : List Nat) (pos target j donor code : Nat) (w d pw pd : Int)
    (h : WindValid ids widths pos target j donor code w d pw pd) :
    pos-1 = (widths.take j).sum+1 ∧ code = 9 ∧ pw = w*100 ∧ pd = d*1000 := by
  obtain ⟨_,_,_,_,_,_,_,_,_,eq,hc,_,_,_,_,hw,hd⟩ := h
  unfold start at eq
  exact ⟨by omega,hc,hw,hd⟩

example : WindValid [1,2,3] [1,2,1] 3 3 1 2 9 4 3 400 3000 := by decide +kernel
end WorldSigma

namespace WorldSigma

/-- A valid local occurrence lies strictly before every later subset.
Zero-width entries are allowed in this lemma. -/
theorem before_later (widths : List Nat) (i j k w : Nat)
    (hi : widths[i]? = some w) (hk : k < w) (hij : i < j) :
    start widths i + k < start widths j := by
  unfold start
  induction widths generalizing i j with
  | nil => simp at hi
  | cons a xs ih =>
    cases j with
    | zero => omega
    | succ j =>
      cases i with
      | zero =>
        simp at hi
        simp
        omega
      | succ i =>
        simp at hi
        have h := ih i j hi (by omega)
        simp only [List.take_succ_cons, List.sum_cons]
        omega

/-- Flattening is injective on valid (subset, occurrence) addresses, even
when some station IDs or measured values are identical. -/
theorem address_unique (widths : List Nat) (i j k l w v : Nat)
    (hi : widths[i]? = some w) (hj : widths[j]? = some v)
    (hk : k < w) (hl : l < v)
    (he : start widths i + k = start widths j + l) :
    i = j ∧ k = l := by
  have eq : i = j := by
    rcases Nat.lt_trichotomy i j with h|h|h
    · have := before_later widths i j k w hi hk h
      omega
    · exact h
    · have := before_later widths j i l v hj hl h
      omega
  subst j
  exact ⟨rfl, by omega⟩

theorem wind_unique (ids widths : List Nat) (pos target j donor code : Nat) (w d pw pd : Int)
    (h : WindValid ids widths pos target j donor code w d pw pd)
    (i k v : Nat) (hi : widths[i]? = some v) (hk : k < v)
    (he : start widths i + k = pos - 1) :
    i = j ∧ k = 1 := by
  obtain ⟨_,_,_,_,_,_,_,_,hw,eq,_⟩ := h
  exact address_unique widths i j k 1 v 2 hi hw hk (by decide) (by omega)

end WorldSigma

namespace WorldSigma

/-- GDAS quartet in centikelvin, tenths of m/s, degrees and tenths of hPa. -/
def toPublished : List Int → Option (List Int)
  | [t,w,d,p] => if t ≥ 0 ∧ w ≥ 0 ∧ d ≥ 0 ∧ p ≥ 0 then
      some [(t-27315)*10,w*100,d*1000,p*100] else none
  | _ => none

def Exclusive (hit alternative named obs : List Int) : Prop :=
  toPublished hit = some obs ∧ toPublished alternative ≠ none ∧ toPublished named ≠ none ∧
  toPublished alternative ≠ some obs ∧ toPublished named ≠ some obs

instance (hit alternative named obs : List Int) : Decidable (Exclusive hit alternative named obs) := by
  unfold Exclusive
  infer_instance

theorem exclusive_unique (hit alternative named obs candidate : List Int)
    (h : Exclusive hit alternative named obs)
    (hc : candidate ∈ [hit, alternative, named]) :
    toPublished candidate = some obs ↔ candidate = hit := by
  obtain ⟨eq,_,_,ha,hn⟩ := h
  simp at hc
  constructor
  · intro hm
    rcases hc with rfl|rfl|rfl <;> simp_all
  · rintro rfl
    exact eq

end WorldSigma

namespace WorldSigma

/-- Only fields present in the supplied GDAS candidate may earn agreement.
The three labels distinguish complete, direction missing, and wind missing. -/
def residual (sid : Nat) (obs raw named : List Int) (kind : Nat) : Bool :=
  match obs, raw with
  | [t,w,_d,p], [a,b,c,e] =>
    sid > 0 && sid ≠ 86971 && toPublished named != none && toPublished named != some obs &&
    a ≥ 0 && t == (a-27315)*10 &&
    match kind with
    | 4 => toPublished raw == some obs
    | 3 => b ≥ 0 && c == -1 && e ≥ 0 && w == b*100 && p == e*100
    | 2 => b == -1 && c == -1 && (e == -1 || (e ≥ 0 && p == e*100))
    | _ => false
  | _, _ => false

theorem residual_excludes_named (sid : Nat) (obs raw named : List Int) (kind : Nat)
    (h : residual sid obs raw named kind = true) :
    toPublished named ≠ some obs ∧ sid ≠ 86971 := by
  unfold residual at h
  split at h
  · simp only [Bool.and_eq_true, decide_eq_true_eq, bne_iff_ne] at h
    exact ⟨h.1.1.1.2, h.1.1.1.1.1.2⟩
  · contradiction

example : residual 1 [0,100,2000,900000] [27315,1,-1,9000] [27316,1,2,9000] 3 := by decide
example : residual 1 [0,100,2000,900000] [27315,1,-1,9000] [27316,1,2,9000] 4 = false := by decide
end WorldSigma
