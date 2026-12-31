import Lean

/-! Conditional on the host-provided physical order, receiver identity,
    field codes, unique reference values and raw donor cells. Integers are
    tenths of mm. -1 denotes an unavailable value. An absent period or
    zero duration cannot satisfy a strong signature. -/
namespace RainPattern

def cleanPair (clean own24 daily maximum rain : Int) : Prop :=
  clean = 1 ∧ 0 ≤ daily ∧ daily = own24 ∧ own24 ≤ maximum ∧ maximum < rain

def selectedFive (family own1 rain : Int) : Prop :=
  family = 1 ∧ 0 ≤ own1 ∧ own1 ≠ rain

instance (c h d m r : Int) : Decidable (cleanPair c h d m r) := by
  unfold cleanPair
  infer_instance

instance (f h r : Int) : Decidable (selectedFive f h r) := by
  unfold selectedFive
  infer_instance

theorem paired_less {c h d m r : Int} (ok : cleanPair c h d m r) : d < r := by
  unfold cleanPair at ok
  omega

theorem no_trace {c h d m r : Int} (excluded : c = 0) : ¬cleanPair c h d m r := by
  unfold cleanPair
  omega

theorem unique_two (i j k : Int) (h : i = 2*j + k) (lo : 0 ≤ k) (hi : k < 2) :
    j = i / 2 ∧ k = i % 2 := by omega

theorem unique_five (i j k : Int) (h : i = 5*j + k) (lo : 0 ≤ k) (hi : k < 5) :
    j = i / 5 ∧ k = i % 5 := by omega

def number (s : String) : Option Int := do
  guard (s.length ≤ 18)
  let n ← s.toInt?
  guard (n ≥ -1 && toString n == s)
  return n

def check (s : String) : Bool := Id.run do
  if s.utf8ByteSize > 512 then return false
  let some [i,site,rain,clean,day,one,daily,mx,family,
            j,k,donor,duration,v,j5,k5,donor5,duration5,v5,e2,e5,h2,h5] :=
    (s.splitOn " ").mapM number | return false
  if !(0 ≤ i && 0 < rain && [site,donor,donor5].all (fun n => 0 ≤ n && n < 100000) &&
    [clean,family,e2,e5,h2,h5].all (fun n => n == 0 || n == 1) &&
    one ≤ mx && daily ≤ mx && i == 2*j+k && 0 ≤ k && k < 2 &&
    i == 5*j5+k5 && 0 ≤ k5 && k5 < 5) then return false
  -- A common donor has one identity. A common cell has one raw reading.
  if j == j5 && (donor != donor5 || (k == k5 && (duration != duration5 || v != v5))) then
    return false
  let localCell := fun (d w x : Int) =>
    d == site && x ≤ mx && (w != 1 || one < 0 || x == one) &&
    (w != 24 || daily < 0 || x == daily)
  if (j == i && !localCell donor duration v) ||
      (j5 == i && !localCell donor5 duration5 v5) then return false
  let a := decide (cleanPair clean daily day mx rain)
  let b := decide (selectedFive family one rain)
  let hit := a && site != donor && 1 ≤ duration && duration ≤ 24 && rain == v
  let hit5 := b && site != donor5 && [1,3,6,12,24].contains duration5 && rain == v5
  return a == (e2 == 1) && b == (e5 == 1) && hit == (h2 == 1) && hit5 == (h5 == 1)

end RainPattern

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    IO.println (line.endsWith "\n" && RainPattern.check (line.dropEnd 1).toString)
