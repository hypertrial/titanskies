import Lean

/-! Conditional proof for a finite set of station reports supplied for one timestamp.
Coordinates are temperature, wind speed and station pressure in thousandths. -/
namespace Triples

structure Reading where
  sid : Nat
  temperature : Int
  speed : Int
  pressure : Int
  deriving DecidableEq

def isMatch (q r : Reading) : Prop :=
  r.sid ≠ q.sid ∧ r.temperature = q.temperature ∧ r.speed = q.speed ∧ r.pressure = q.pressure

instance (q r : Reading) : Decidable (isMatch q r) := by unfold isMatch; infer_instance

def search (q : Reading) (xs : List Reading) := xs.filter fun r => decide (isMatch q r)

theorem exact_search (q r : Reading) (xs : List Reading) :
    r ∈ search q xs ↔ r ∈ xs ∧ isMatch q r := by simp [search]

theorem singleton (q r : Reading) (xs : List Reading) (h : search q xs = [r]) :
    r ∈ xs ∧ isMatch q r ∧ ∀ s ∈ xs, isMatch q s → s = r := by
  have hr := (exact_search q r xs).mp (by simp [h])
  refine ⟨hr.1,hr.2,?_⟩
  intro s hs hm
  have mem := (exact_search q s xs).mpr ⟨hs,hm⟩
  simpa [h] using mem

theorem no_match (q : Reading) (xs : List Reading) :
    search q xs = [] ↔ ∀ r ∈ xs, ¬ isMatch q r := by
  simp [search, List.filter_eq_nil_iff]

theorem preserve_copies (q : Reading) (a b : List Reading) :
    search q (a ++ b) = search q a ++ search q b := by simp [search]

theorem same_message_previous (a b : Nat) :
    (a : Int) - (b : Int) = 1 ↔ a = b+1 := by omega

def parseReports : List Int → Option (List Reading)
  | [] => some []
  | s::t::w::p::rest => do
    guard (0 ≤ s ∧ s ≤ 99999)
    return ⟨s.toNat,t,w,p⟩ :: (← parseReports rest)
  | _ => none

def result (q : Reading) (xs : List Reading) : Int :=
  match search q xs with
  | [] => -1
  | [r] => r.sid
  | _ => -2

theorem identified (q : Reading) (xs : List Reading) (id : Nat) :
    result q xs = id ↔ ∃ r, search q xs = [r] ∧ r.sid = id := by
  unfold result
  cases h : search q xs with
  | nil => simp
  | cons r rs =>
    cases rs with
    | nil => simp; omega
    | cons => simp

/-- Conditional example from the two selected raw subsets in the April replay. -/
theorem april_example :
    search ⟨76122,23200,2400,1006900⟩
      [⟨76061,(29635-27315)*10,24*100,10069*100⟩,
       ⟨76122,(29215-27315)*10,0,8521*100⟩] =
      [⟨76061,23200,2400,1006900⟩] := by decide

end Triples

def main : IO Unit := do
  let input ← IO.getStdin
  let mut count := 0
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let some (code::tokens) := (line.trimAscii.toString.splitOn " ").mapM String.toInt?
      | throw (IO.userError "bad triple")
    let some (q::reports) := Triples.parseReports tokens | throw (IO.userError "invalid reports")
    unless Triples.result q reports == code do throw (IO.userError s!"incorrect match after {count}")
    count := count + 1
  if count == 0 then throw (IO.userError "empty batch")
  IO.println count
