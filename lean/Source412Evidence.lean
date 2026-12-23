import SigmaIndependent
import WorldSigma

/-! Conditional certificates over supplied byte slices and subset widths. The
locations and BUFR descriptor interpretation remain external assumptions. -/
namespace Source412Evidence
open SigmaIndependent

def pair (speedBytes speedPad directionBytes directionPad : Nat) (pw pd : Int) : Bool :=
  speedPad < 8 && directionPad < 8 &&
  decide (wind (extract speedBytes speedPad 12) (extract directionBytes directionPad 9) pw pd)

def address (widths : List Nat) (pos donor : Nat) : Bool :=
  decide (0 < pos ∧ widths[donor]? = some 2 ∧ WorldSigma.start widths donor + 2 = pos)

theorem pair_sound (s sp d dp : Nat) (pw pd : Int)
    (h : pair s sp d dp pw pd = true) :
    wind (extract s sp 12) (extract d dp 9) pw pd := by
  simp [pair] at h
  exact h.2

theorem address_sound (widths : List Nat) (pos donor : Nat)
    (h : address widths pos donor = true) :
    widths[donor]? = some 2 ∧ WorldSigma.start widths donor + 2 = pos := by
  simp [address] at h
  exact ⟨h.2.1, h.2.2⟩

/-- A successful differing-pair check rules out the named primary as the
source of both reported wind components, conditional on the supplied slices. -/
theorem own_falsified (s sp d dp : Nat) (pw pd : Int)
    (h : pair s sp d dp pw pd = false) :
    ¬ (sp < 8 ∧ dp < 8 ∧ wind (extract s sp 12) (extract d dp 9) pw pd) := by
  simp [pair] at h
  rintro ⟨hs, hd, hw⟩
  exact h hs hd hw

example : pair 301 0 127 0 30100 127000 = true := by decide
example : pair 301 0 127 0 30200 127000 = false := by decide
end Source412Evidence

namespace Source412Evidence

/-- Prefix widths preceding a donor are one or two occurrences. -/
def Widths (xs : List Nat) : Prop := ∀ x ∈ xs, x = 1 ∨ x = 2

theorem width_bounds (xs : List Nat) (h : Widths xs) :
    xs.length ≤ xs.sum ∧ xs.sum ≤ 2 * xs.length := by
  induction xs with
  | nil => simp
  | cons a xs ih =>
    have ha : a = 1 ∨ a = 2 := h a (by simp)
    have hx : Widths xs := by
      intro x hx
      exact h x (by simp [hx])
    have hb := ih hx
    simp only [List.length_cons, List.sum_cons]
    rcases ha with rfl | rfl <;> omega

/-- A one-based primary position and donor index share the same prefix. -/
def Primary (xs : List Nat) (j t : Nat) : Prop :=
  Widths xs ∧ j = xs.length + 1 ∧ t = xs.sum + 1

theorem primary_bounds (xs : List Nat) (j t : Nat) (h : Primary xs j t) :
    j ≤ t ∧ t ≤ 2*j - 1 := by
  obtain ⟨hw, rfl, rfl⟩ := h
  have hb := width_bounds xs hw
  omega

theorem twos_sum (xs : List Nat) (h : ∀ x ∈ xs, x = 2) : xs.sum = 2 * xs.length := by
  induction xs with
  | nil => simp
  | cons a xs ih =>
    have ha := h a (by simp)
    have hx : ∀ x ∈ xs, x = 2 := by
      intro x hx
      exact h x (by simp [hx])
    simp only [List.length_cons, List.sum_cons]
    rw [ha, ih hx]
    omega

theorem all_twos_primary (xs : List Nat) (j t : Nat) (h : Primary xs j t)
    (ht : ∀ x ∈ xs, x = 2) : t = 2*j - 1 := by
  obtain ⟨_, rfl, rfl⟩ := h
  have hs := twos_sum xs ht
  omega

/-- Every integer between the bounds is realized by a width-one/two prefix. -/
theorem primary_exists (j t : Nat) (hj : 0 < j) (hl : j ≤ t) (hu : t ≤ 2*j - 1) :
    ∃ xs, Primary xs j t := by
  let xs := List.replicate (t-j) 2 ++ List.replicate (2*j-1-t) 1
  have hlen : xs.length = j-1 := by
    simp [xs]
    omega
  have hsum : xs.sum = t-1 := by
    simp [xs, List.sum_replicate_nat]
    omega
  refine ⟨xs, ?_, ?_, ?_⟩
  · intro x hx
    simp [xs] at hx
    omega
  · omega
  · omega

/-- Two primary positions from one stream cannot be chosen independently:
there are one or two occurrences for each intervening subset. -/
theorem primary_joint (before between : List Nat) (j₁ j₂ t₁ t₂ : Nat)
    (h₁ : Primary before j₁ t₁) (h₂ : Primary (before ++ between) j₂ t₂) :
    j₁ ≤ j₂ ∧ j₂-j₁ ≤ t₂-t₁ ∧ t₂-t₁ ≤ 2*(j₂-j₁) := by
  obtain ⟨_, rfl, rfl⟩ := h₁
  obtain ⟨hw, rfl, rfl⟩ := h₂
  have hb : Widths between := by
    intro x hx
    exact hw x (by simp [hx])
  have bounds := width_bounds between hb
  simp only [List.length_append, List.sum_append]
  omega

/-- A two-station roster admits no cross-donor primary at the uniform-two
position, even if the two station identities are permuted. -/
theorem two_station_uniform_position (j t : Nat) (hj : 0 < j) (ht : t ≤ 2)
    (he : t = 2*j - 1) : j = 1 ∧ t = 1 := by
  omega

-- One before the all-two location; one above that location is impossible.
example : Primary [2, 1, 2] 4 6 ∧ 6 + 1 = 2*4-1 := by
  simp [Primary, Widths]
example : ¬ ∃ xs, Primary xs 4 8 := by
  rintro ⟨xs, h⟩
  have := primary_bounds xs 4 8 h
  omega
-- Each coordinate is individually admissible, but this pair cannot share a stream.
example : ¬ ∃ before between, Primary before 2 3 ∧ Primary (before ++ between) 3 3 := by
  rintro ⟨before, between, h₁, h₂⟩
  have := primary_joint before between 2 3 3 3 h₁ h₂
  omega
example : Primary [1, 2, 1] 4 5 := by simp [Primary, Widths]
example : Primary [2, 2, 1, 2] 5 8 := by simp [Primary, Widths]
end Source412Evidence

namespace Source412Evidence

/-- Decide whether the retained slot sequence embeds in the supplied roster.
Zero is an anonymous slot marker, never evidence of a shared station identity. -/
def embeds : List Nat → List Nat → Bool
  | [], _ => true
  | _ :: _, [] => false
  | x :: xs, y :: ys =>
    if x == y then embeds xs ys else embeds (x :: xs) ys

theorem embeds_sound (xs ys : List Nat) (h : embeds xs ys = true) :
    List.Sublist xs ys := by
  induction ys generalizing xs with
  | nil =>
    cases xs with
    | nil => exact .slnil
    | cons => simp [embeds] at h
  | cons y ys ih =>
    cases xs with
    | nil => exact List.nil_sublist _
    | cons x xs =>
      by_cases he : x = y
      · subst x
        simp [embeds] at h
        exact .cons_cons _ (ih _ h)
      · simp [embeds, he] at h
        exact .cons _ (ih _ h)

def restored (raw projected : List Nat) (t j rt rj target donor : Nat) : Bool :=
  decide (0 < j ∧ 0 < t ∧ 0 < rj ∧ 0 < rt ∧ target > 0 ∧ donor > 0 ∧ target ≠ donor ∧
    projected[t-1]? = some target ∧ projected[j-1]? = some donor ∧
    raw[rt-1]? = some target ∧ raw[rj-1]? = some donor ∧
    (t < j ∨ t > 2*j-1) ∧ rt = 2*rj-1)

end Source412Evidence

/-- Conditional split-source arithmetic on supplied primary values. -/
def Source412Evidence.mixed (t p w d pt pp pw pd : Int) : Bool :=
  decide (t ≥ 0 ∧ p ≥ 0 ∧ w ≥ 0 ∧ d ≥ 0 ∧ pt = (t-27315)*10 ∧ pp = p*100 ∧ pw = w*100 ∧ pd = d*1000)

namespace Source412Evidence

theorem beyond_primary (j t : Nat) (h : 2*j - 1 < t) :
    ¬ ∃ xs, Primary xs j t := by
  rintro ⟨xs, hx⟩
  have b := primary_bounds xs j t hx
  omega

theorem excludes_permutation (n : Nat) (h : n ≤ 2) :
    ¬ ∃ j t : Nat, 0 < j ∧ t ≤ n ∧ t ≠ j ∧ t = 2*j - 1 := by
  rintro ⟨j,t,hj,ht,hne,he⟩
  have b := two_station_uniform_position j t hj (by omega) he
  omega

end Source412Evidence

/-- The two-slot exclusion survives mixed one/two widths and reordering. -/
theorem Source412Evidence.two_slot_identity (xs : List Nat) (j t : Nat)
    (h : Source412Evidence.Primary xs j t) (ht : t ≤ 2) : j = t := by
  have b := Source412Evidence.primary_bounds xs j t h
  have hj : j = xs.length + 1 := h.2.1
  omega

namespace Source412Evidence

/-- Raw fields in BUFR order as used by the audit: centikelvin, tenths of
m/s, degrees and tens of pascals. All-ones denotes a missing field. -/
def quartet (t w d p : Nat) : List (Option Int) :=
  [if t < 65535 then some (((t : Int)-27315)*10) else none,
   if w < 4095 then some ((w : Int)*100) else none,
   if d < 511 then some ((d : Int)*1000) else none,
   if p < 16383 then some ((p : Int)*100) else none]

def overlay (original correction : List (Option Int)) : List (Option Int) :=
  List.zipWith (fun x y => y.or x) original correction

/-- Exact, conditional exclusion of every policy choosing a single member
of an enumerated set. No assertion that the set contains all transmissions. -/
theorem excludes_selection {α : Type} [DecidableEq α] (candidates : List α) (observed : α)
    (h : candidates.contains observed = false) :
    ∀ x ∈ candidates, x ≠ observed := by
  intro x hx eq
  subst x
  simp [hx] at h

/-- Reordering cannot supply an absent vector. -/
theorem excludes_reorder {α : Type} [DecidableEq α] (xs ys : List α) (v : α)
    (absent : xs.contains v = false) (p : xs.Perm ys) : v ∉ ys := by
  intro h
  exact excludes_selection xs v absent v (p.mem_iff.mpr h) rfl

/-- No atomic choice between two versions can explain a split result. -/
theorem split_only (a b v : List (Option Int))
    (h : overlay a b = v ∧ a ≠ v ∧ b ≠ v) :
    overlay a b = v ∧ ∀ x ∈ [a,b], x ≠ v := by
  refine ⟨h.1, ?_⟩
  intro x hx
  simp only [List.mem_cons, List.not_mem_nil, or_false] at hx
  rcases hx with rfl | rfl
  · exact h.2.1
  · exact h.2.2

end Source412Evidence
