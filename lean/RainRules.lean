import Lean

/-! Executable model of selected Source 412 rules. These results concern the
model, not archive contents, crosswalk correctness, or physical rainfall. -/
namespace RainRules

def slot (i : Nat) : Nat × Nat := (i / 5, i % 5)

theorem slot_reconstruct (i : Nat) : (slot i).1 * 5 + (slot i).2 = i := by
  simp only [slot]
  omega

theorem slot_period_bound (i : Nat) : (slot i).2 < 5 := by
  simp [slot, Nat.mod_lt]

theorem latvia_witness (s d w : Int) (a : 14*s+d=2*w+4)
    (b : 23*s+d=4*w+3) (c : 24*s+d=4*w+4) :
    s=1 ∧ d=0 ∧ w=5 := by omega

theorem mexico_witness (s d w : Int) (a : 44*s+d=8*w+4)
    (b : 24*s+d=4*w+4) (c : 58*s+d=11*w+3) :
    s=1 ∧ d=0 ∧ w=5 := by omega

structure Observation where
  station : String
  time : Int
  amount : Nat
  deriving Repr, DecidableEq

/-- Trailing period: start excluded, end included, in a common time unit. -/
def inWindow (endTime width time : Int) : Bool :=
  decide (endTime - width < time ∧ time ≤ endTime)

theorem inWindow_iff (e w t : Int) :
    inWindow e w t = true ↔ e - w < t ∧ t ≤ e := by
  simp [inWindow]

theorem zero_or_negative_window_empty (e w t : Int) (h : w ≤ 0) :
    inWindow e w t = false := by
  simp [inWindow]; omega

def select (station : String) (e w : Int) (xs : List Observation) : List Observation :=
  xs.filter (fun x => x.station == station && inWindow e w x.time)

theorem selected_station (station : String) (e w : Int) (xs : List Observation)
    (x : Observation) (h : x ∈ select station e w xs) : x.station = station := by
  simp [select] at h
  exact h.2.1

theorem selected_window (station : String) (e w : Int) (xs : List Observation)
    (x : Observation) (h : x ∈ select station e w xs) :
    e - w < x.time ∧ x.time ≤ e := by
  simp [select, inWindow] at h
  exact h.2.2

/-- Sum supplied observations; completeness and duplicate exclusion are external. -/
def total (xs : List Observation) : Nat := (xs.map Observation.amount).sum

theorem total_append (xs ys : List Observation) : total (xs ++ ys) = total xs + total ys := by
  simp [total, List.sum_append]

/-- Attribute only when exactly one candidate remains, including duplicate entries. -/
def unique {α : Type} (xs : List α) : Option α :=
  match xs with
  | [x] => some x
  | _ => none

theorem unique_sound {α : Type} (xs : List α) (x : α)
    (h : unique xs = some x) : xs = [x] := by
  cases xs with
  | nil => simp [unique] at h
  | cons a rest =>
    cases rest with
    | nil => simp [unique] at h; simp [h]
    | cons b rest => simp [unique] at h

theorem unique_attribution {α : Type} (xs : List α) (x y : α)
    (hx : unique xs = some x) (hy : unique xs = some y) : x = y := by
  rw [hx] at hy
  exact Option.some.inj hy

example : slot 14 = (2, 4) := by decide
example : slot 24 = (4, 4) := by decide
example : inWindow 24 24 0 = false := by decide
example : inWindow 24 24 24 = true := by decide
example : unique [1, 1] = (none : Option Nat) := by decide
example : total (select "A" 24 24
  [⟨"A", 0, 100⟩, ⟨"A", 1, 3⟩, ⟨"B", 2, 7⟩, ⟨"A", 24, 5⟩]) = 8 := by decide
end RainRules
