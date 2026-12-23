import Lean

/-! Belgian receiver panel. IEM readings are represented in billionths of
Fahrenheit, knots and degrees. The grid predicates exclude half-way ties. -/
namespace Boundary412

def thermal (f k : Int) : Prop :=
  Int.natAbs (f - 32000000000 - (k - 27315) * 18000000) < 9000000

def wind (kn w : Int) : Prop :=
  Int.natAbs (kn * 463 - w * 90000000000) < 45000000000

instance (f k : Int) : Decidable (thermal f k) := by unfold thermal; infer_instance
instance (kn w : Int) : Decidable (wind kn w) := by unfold wind; infer_instance

theorem unique_temperature {f k k' : Int} (a : thermal f k) (b : thermal f k') : k = k' := by
  unfold thermal at *
  omega

theorem unique_speed {kn w w' : Int} (a : wind kn w) (b : wind kn w') : w = w' := by
  unfold wind at *
  omega

theorem excludes_local {f own donor : Int} (h : thermal f own) (d : own ≠ donor) :
    ¬ thermal f donor := fun a => d (unique_temperature h a)

def roster : Array Int := #[6414,6418,6434,6438,6439,6447,6455,6459,6464,6472,6477,6484,6494]

abbrev Row := Array Int

def parse (s : String) : Option Row := do
  let r := (← (s.splitOn " ").mapM String.toInt?).toArray
  guard (r.size == 28)
  return r

def independent (r : Row) : Bool :=
  decide (thermal r[8]! r[3]!) && decide (wind r[9]! r[4]!) &&
  r[10]! == r[6]! * 1000000000 && decide (thermal r[11]! r[7]!)

def gdas (r : Row) : Bool :=
  r[12]! == 1 && r.extract 13 18 == r.extract 3 8

def matchesReport (r donor : Row) : Bool :=
  donor[5]! > 0 && r[23]! == (donor[3]! - 27315)*10 &&
  r[24]! == donor[4]!*100 && r[25]! == donor[5]!*100 && r[26]! == donor[6]!*1000

def check (rows : Array Row) : Option (Array Nat) := do
  guard (rows.size == 936)
  let mut totals := Array.replicate 8 0
  for n in [:rows.size] do
    let r := rows[n]!
    let i := n%13
    let base := n-i
    let d := rows[base+i/2]!
    guard (r[0]! == Int.ofNat (n/13) && r[1]! == Int.ofNat i && r[2]! == roster[i]!)
    guard (r[3]! > 0 && r[4]! >= 0 && r[7]! > 0 && r[12]! >= 0)
    guard ((r.extract 18 23).all (fun x => x == 0 || x == 1))
    let numeric := (r.extract 18 22).all (· == 1)
    let positional := numeric && i%2 == 0 && matchesReport r d
    let unique := ((rows.extract base (base+13)).filter (matchesReport r)).size == 1
    let different := positional && unique && d[2]! != r[2]!
    let mixed := different && r[22]! == 1 && r[27]! == (r[7]! - 27315)*10
    let evidence := mixed && independent r && independent d
    let flags := #[independent r, gdas r, numeric, positional, different, mixed, evidence,
      evidence && gdas r && gdas d]
    for j in [:flags.size] do
      if flags[j]! then totals := totals.modify j (· + 1)
  return totals


/-- In a uniform repeated field the occurrence and station coordinate are
uniquely fixed by the flattened position. Zero width has no valid occurrence. -/
theorem coordinate {width i k occ : Nat} (h : i = k*width + occ) (bound : occ < width) :
    i / width = k ∧ i % width = occ := by
  subst i
  rw [Nat.add_comm, Nat.mul_comm, Nat.add_mul_div_left _ _ (by omega : 0 < width),
      Nat.div_eq_of_lt bound, Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt bound]
  simp

/-- A changed candidate that matches exactly excludes both alternatives,
provided all three measurements are compared at the same time and are distinct. -/
theorem separates {α : Type} {published donor own previous : α}
    (exactMatch : published = donor) (a : donor ≠ own) (b : donor ≠ previous) :
    published ≠ own ∧ published ≠ previous := by
  subst published
  exact ⟨a,b⟩

def event (before after : Array Nat) (old now sid prev donor : Nat)
    (prior expected current pred localValue : List Nat) (stale : Option (List Nat)) (code : Nat) : Bool :=
  old % 2 == 0 && now % 2 == 0 && before[old]? == some sid && after[now]? == some sid &&
  before[old/2]? == some prev && after[now/2]? == some donor && prev != donor &&
  sid != donor && sid != prev && prior == expected && pred != localValue &&
  (stale.isSome || !(after.contains prev)) &&
  (stale != some pred && stale != some localValue) &&
  code == (if current == pred then 1 else if stale == some current then 2 else if current == localValue then 3 else 4)

def persists (r : Row) : Bool :=
  r.size == 14 && r[0]! != r[1]! && r[0]! == r[8]! &&
  r[12]! == 1 && r[13]! == 1 && r.extract 2 5 == r.extract 9 12 &&
  r[2]! != r[5]! && r[3]! != r[6]! && r[4]! != r[7]!

theorem unchanged_disagreement {α : Type} {old later localValue : α}
    (h : old = later) (d : old ≠ localValue) : later ≠ localValue := h ▸ d

end Boundary412

def main (args : List String) : IO Unit := do
  if let ["persistence", input] := args then
    let stream ← IO.FS.Handle.mk input .read
    let mut count := 0
    repeat
      let line ← stream.getLine
      if line.isEmpty then break
      let some cells := (line.trimAscii.toString.splitOn " ").mapM String.toInt?
        | throw (IO.userError "invalid certificate")
      unless Boundary412.persists cells.toArray do throw (IO.userError s!"failed at {count}")
      count := count + 1
    if count == 0 then throw (IO.userError "empty")
    IO.println count
    return
  let [file] := args | throw (IO.userError "expected panel.txt")
  let some rows := (← IO.FS.lines file).mapM Boundary412.parse | throw (IO.userError "invalid row")
  let some counts := Boundary412.check rows | throw (IO.userError "invalid panel")
  IO.println counts
