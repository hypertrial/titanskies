import CorrectionEvidence

/-! Exact presence, value and source constraints on the supplied paired sample.
    External source fields are censored only when explicitly requested. -/
namespace DecisionEvidence
open CorrectionEvidence Source412Evidence

inductive Rule where
  | original | correction | originalFill | correctionFill
  deriving DecidableEq, Repr

open Rule

def rules := [original, correction, originalFill, correctionFill]

inductive Field where
  | numeric (value : Int)
  | blank
  | alternate (value : Int)
  | unresolved
  deriving DecidableEq, Repr

open Field

abbrev Record := Vector4 × Vector4 × List Field

def prediction (r : Rule) (a b : Vector4) : Vector4 :=
  match r with
  | original => a
  | correction => b
  | originalFill => overlay b a
  | correctionFill => overlay a b

def agreesField (censor : Bool) (x : Option Int) : Field → Bool
  | numeric n => x == some n
  | blank => x.isNone
  | alternate n => censor || x == some n
  | unresolved => false

def matchesRow (censor : Bool) (r : Rule) (row : Record) : Bool :=
  let (a,b,obs) := row
  decide (a.length = 4 ∧ b.length = 4 ∧ obs.length = 4) &&
    ((prediction r a b).zip obs).all (fun (x,v) => agreesField censor x v)

def feasible (censor : Bool) (rows : List Record) : List Rule :=
  rules.filter fun r => rows.all (matchesRow censor r)

theorem iff_shared (censor : Bool) (rows : List Record) (r : Rule) :
    r ∈ feasible censor rows ↔ ∀ row ∈ rows, matchesRow censor r row = true := by
  have h : r ∈ rules := by cases r <;> simp [rules]
  simp [feasible, h, List.all_eq_true]

theorem required (rows : List Record) (r : Rule) (h : feasible true rows = [r])
    (library : List Rule)
    (cover : ∃ k ∈ library, ∀ row ∈ rows, matchesRow true k row = true) : r ∈ library := by
  obtain ⟨k, hk, ok⟩ := cover
  have he := (iff_shared true rows k).mpr ok
  rw [h, List.mem_singleton] at he
  exact he ▸ hk

theorem impossible {α : Type} (x y : α) (h : x = y)
    (a b : List Record) (ha : ∀ r ∈ feasible true a, r ∉ feasible true b) :
    ¬ ∃ policy : α → Rule, policy x ∈ feasible true a ∧ policy y ∈ feasible true b := by
  subst y
  rintro ⟨policy, h₁, h₂⟩
  exact ha _ h₁ h₂

theorem blank_is_missing (c : Bool) (x : Option Int) :
    agreesField c x blank = true ↔ x = none := by cases x <;> simp [agreesField]

example : agreesField true (some 0) blank = false := by decide
example : agreesField true none (alternate 0) = true := by decide
example : agreesField false none (alternate 0) = false := by decide
example : agreesField true none unresolved = false := by decide
end DecisionEvidence

namespace DecisionEvidence
open CorrectionEvidence

/-- Each row contains its actual occurrences. A fixed-width miss predicts no values. -/
def routed (cells : List (List Vector4)) (index : Nat) (fixed : Bool) : Vector4 :=
  let v := if fixed then cells[index / 2]?.bind (fun row => row[index % 2]?) else cells.flatten[index]?
  v.getD [none,none,none,none]

def numericOnly (xs : Vector4) (obs : List Field) : Bool :=
  xs.length == 4 && obs.length == 4 &&
    (xs.zip obs).all fun (v,f) => match f with
      | .numeric n => v == some n
      | .unresolved => false
      | _ => true

def validRoutes (cells : List (List Vector4)) (index : Nat) (a b : Vector4) : Bool :=
  index < cells.length && cells.all (fun r => r.length == 1 || r.length == 2) &&
    routed cells index false == a && routed cells index true == b

/-- Reject invalid routes, but keep wins for either rule, ties and joint failures. -/
def routingScores (cells : List (List Vector4)) (index : Nat) (a b : Vector4) (obs : List Field) :
    Option ((Bool × Bool) × (Bool × Bool)) :=
  if validRoutes cells index a b && a != b then
    some ((numericOnly a obs, numericOnly b obs),
          (matchesRow true .original (a,b,obs), matchesRow true .correction (a,b,obs)))
  else none

-- At position three, three single-occurrence subsets can favor the fixed rule.
example :
    let a : Vector4 := [some 1,none,none,none]
    let b : Vector4 := [some 2,none,none,none]
    routingScores [[a],[b],[a]] 2 a b [.numeric 2,.blank,.blank,.blank] =
      some ((false,true),(false,true)) := by decide +kernel

def separates (cells : List (List Vector4)) (index : Nat) (a b : Vector4) (obs : List Field) : Bool :=
  validRoutes cells index a b && numericOnly a obs && !numericOnly b obs

theorem routing_difference (cells : List (List Vector4)) (i : Nat) (a b : Vector4) (obs : List Field)
    (h : separates cells i a b obs = true) : routed cells i false ≠ routed cells i true := by
  simp only [separates, validRoutes, Bool.and_eq_true, beq_iff_eq, Bool.not_eq_true'] at h
  intro he
  have eq := h.1.1.1.2.symm.trans (he.trans h.1.1.2)
  subst b
  exact Bool.noConfusion (h.1.2.symm.trans h.2)
end DecisionEvidence

namespace DecisionEvidence

/-- A lower cutoff can explain presence when all predicted-but-blank values
    lie below all predicted values at numeric publications. -/
def boundedPresence (lo hi : Int) (xs : List (Int × Bool)) : Bool :=
  xs.all fun (value,present) => if present then decide (hi ≤ value) else decide (value ≤ lo)

theorem any_cut (lo hi cut : Int) (xs : List (Int × Bool))
    (ok : boundedPresence lo hi xs = true) (h : lo < cut ∧ cut ≤ hi) :
    ∀ x ∈ xs, (cut ≤ x.1 ↔ x.2 = true) := by
  intro x hx
  obtain ⟨v,p⟩ := x
  have hoff := (List.all_eq_true.mp ok) (v,p) hx
  cases p <;> simp at hoff ⊢ <;> omega

theorem sharp_cut (lo hi cut : Int) (xs : List (Int × Bool))
    (ok : boundedPresence lo hi xs = true)
    (low : (lo,false) ∈ xs) (high : (hi,true) ∈ xs) :
    (∀ x ∈ xs, (cut ≤ x.1 ↔ x.2 = true)) ↔ lo < cut ∧ cut ≤ hi := by
  constructor
  · intro h
    have a := h _ low
    have b := h _ high
    simp at a b
    omega
  · exact any_cut lo hi cut xs ok

end DecisionEvidence

namespace DecisionEvidence
open CorrectionEvidence

def screened (t p : Int) (xs : Vector4) : Vector4 :=
  match xs with
  | [a,b,c,d] => [a.filter (fun v => decide (t ≤ v)), b,c,d.filter (fun v => decide (p ≤ v))]
  | _ => []

abbrev TestRow := Vector4 × List Field × Bool

/-- Raw fits, new fits at code 9, remaining numeric conflicts and other outcomes.
    A raw fit that is lost is included in the fourth category. -/
def screenCounts (t p : Int) (rows : List TestRow) : Nat × Nat × Nat × Nat :=
  rows.foldl (fun (a,b,c,d) (v,obs,nine) =>
    let before := matchesRow true .original (v,v,obs)
    let w := screened t p v
    let after := matchesRow true .original (w,w,obs)
    if before && after then (a+1,b,c,d)
    else if !before && after && nine then (a,b+1,c,d)
    else if !after && !numericOnly v obs then (a,b,c+1,d)
    else (a,b,c,d+1)) (0,0,0,0)

example : screened 0 3 [some 0,none,some 0,some 2] = [some 0,none,some 0,none] := by decide
end DecisionEvidence
