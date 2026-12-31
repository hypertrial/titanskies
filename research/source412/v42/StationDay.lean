import Lean

/-! Arithmetic for a declared station-day and one of its three measured
quantities, in thousandths. The host checks the physical roster, UTC date,
cross-axis hit identity, reference provenance and completeness of the stream.
This checker has no authority over those inputs. -/
namespace StationDay

structure Observation where
  hour : Nat
  published : Int
  named : Int
  hit : Bool
  change : Int

def delta (x : Observation) : Int :=
  if x.hit then x.named - x.published else 0

def replaced (x : Observation) : Int :=
  if x.hit then x.named else x.published

def total (f : Observation → Int) (xs : List Observation) := (xs.map f).sum

theorem substitution (xs : List Observation) :
    total replaced xs = total Observation.published xs + total delta xs := by
  induction xs with
  | nil => rfl
  | cons a xs ih =>
    simp only [total, List.map_cons, List.sum_cons] at ih ⊢
    cases h : a.hit <;> simp [replaced, delta, h] <;> omega

theorem envelope (xs : List Observation) :
    total (fun x => min (delta x) 0) xs + total (fun x => max (delta x) 0) xs = total delta xs := by
  induction xs with
  | nil => rfl
  | cons a xs ih =>
    simp only [total, List.map_cons, List.sum_cons] at ih ⊢
    omega

def agrees (sum mean : Int) : Bool := decide ((sum - 24 * mean).natAbs < 1200)
def reaches (change : Int) : Bool := decide (24000 ≤ change.natAbs)

-- Cross-multiply the exact comparison with 1/20 of a published unit.
theorem strict_mean (sum mean : Int) :
    agrees sum mean = true ↔ 20 * (sum - 24 * mean).natAbs < 24 * 1000 := by
  simp only [agrees, decide_eq_true_eq]
  omega

theorem degree (change : Int) :
    reaches change = true ↔ change ≤ -24000 ∨ 24000 ≤ change := by
  simp only [reaches, decide_eq_true_eq]
  omega

def valid (xs : List Observation) : Bool :=
  xs.map Observation.hour == List.range 24 && xs.any Observation.hit &&
    xs.all (fun x => x.change == delta x && (!x.hit || x.named != x.published))

theorem checked_changes (xs : List Observation) (h : valid xs = true) :
    total Observation.change xs = total delta xs := by
  have ok : ∀ x ∈ xs, x.change = delta x := by
    simp [valid] at h
    exact fun x hx => (h.2 x hx).1
  exact congrArg List.sum (List.map_congr_left ok)

def number (text : String) : Option Int := do
  guard (text.length ≤ 20)
  let i ← text.toInt?
  guard (toString i == text)
  return i

def bit : String → Option Bool
  | "0" => some false
  | "1" => some true
  | _ => none

def observations : List String → Option (List Observation)
  | [] => some []
  | h :: p :: n :: b :: d :: rest => do
    let hour ← number h
    guard (0 ≤ hour)
    return ⟨hour.toNat, ← number p, ← number n, ← bit b, ← number d⟩ :: (← observations rest)
  | _ => none

def check (line : String) : Option Bool := do
  guard (line.utf8ByteSize ≤ 4096)
  let fields := line.splitOn " "
  guard (fields.length == 130)
  let axis :: reference :: code :: s :: d :: lo :: hi :: k :: ok :: big :: values := fields
    | none
  guard (["0", "1", "2"].contains axis && !code.isEmpty && !code.toList.any Char.isWhitespace)
  let xs ← observations values
  guard (valid xs)
  let sum := total Observation.published xs
  let change := total delta xs
  let matchesMean ← if reference == "NA" then some false else do
    let mean ← number reference
    pure (code == "24" && agrees sum mean)
  return (← number s) == sum && (← number d) == change &&
    (← number lo) == total (fun x => min (delta x) 0) xs &&
    (← number hi) == total (fun x => max (delta x) 0) xs &&
    (← number k) == Int.ofNat (xs.filter Observation.hit).length &&
    (← bit ok) == matchesMean && (← bit big) == reaches change

end StationDay

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let value := line.endsWith "\n" && (StationDay.check (line.dropEnd 1).toString).getD false
    IO.println value
