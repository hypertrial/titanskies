import Lean

namespace Audit
structure Obs where
  id : Nat
  t : Int
  w : Int
  p : Int
  deriving DecidableEq, Repr

def close (x y : Int) : Bool := decide (x - 100 ≤ y ∧ y ≤ x + 100)
def fits (q r : Obs) : Bool :=
  q.id != r.id && close q.t r.t && close q.w r.w && close q.p r.p

def bucket (q r : Obs) : Bool :=
  r.p == q.p - 100 || r.p == q.p || r.p == q.p + 100

theorem grid (p q : Int) (hp : p % 100 = 0) (hq : q % 100 = 0) :
    close p q = true ↔ q = p-100 ∨ q = p ∨ q = p+100 := by
  simp [close]; omega

/-- Equality as lists preserves copies and order. -/
theorem exhaustive (q : Obs) (xs : List Obs) (hq : q.p % 100 = 0)
    (hx : ∀ r ∈ xs, r.p % 100 = 0) :
    (xs.filter (bucket q)).filter (fits q) = xs.filter (fits q) := by
  induction xs with
  | nil => rfl
  | cons r rs ih =>
    have tail := ih (fun s hs => hx s (by simp [hs]))
    by_cases h : bucket q r = true
    · simp [List.filter_cons,h,tail]
    · have no : fits q r = false := by
        have g := grid q.p r.p hq (hx r (by simp))
        simp [bucket] at h
        have z : close q.p r.p = false := by cases e : close q.p r.p <;> simp_all
        simp [fits,z]
      simp [h,no,tail]

theorem separated (x y a b : Int) (gap : x+100 < y ∨ y+100 < x)
    (ha : x-50 ≤ a ∧ a ≤ x+50) (hb : y-50 ≤ b ∧ b ≤ y+50) : a ≠ b := by omega

/-- Sum of hydrostatic layer loads in milli-hPa, bounded by layer thickness
    in metres times a stipulated minimum pressure loss per metre. -/
theorem hydro (layers : List (Int × Int)) (k : Int)
    (h : ∀ z ∈ layers, k * z.1 ≤ z.2) :
    k * (layers.map Prod.fst).sum ≤ (layers.map Prod.snd).sum := by
  induction layers with
  | nil => simp
  | cons z zs ih =>
    simp only [List.map_cons,List.sum_cons,Int.mul_add]
    exact Int.add_le_add (h z (by simp)) (ih fun a ha => h a (by simp [ha]))

theorem april_pressure (sea loss height actual : Int)
    (hs : sea ≤ 1080000) (hz : 1400 ≤ height) (hl : 60*height ≤ loss)
    (hm : 1006850 ≤ actual) : actual ≠ sea-loss := by omega

def rawBits (b : ByteArray) (start width : Nat) : Option Nat := do
  guard (start + width ≤ b.size * 8)
  let mut v := 0
  for i in [start:start+width] do
    v := v*2 + (b[i/8]!.toNat >>> (7-i%8)) % 2
  return v

def bits (b : ByteArray) (start width : Nat) : Option Nat := do
  let v ← rawBits b start width
  guard (v+1 < 2^width)
  return v

def field (b : ByteArray) (start width scale : Nat) : Int :=
  match bits b start width with
  | none => -999999
  | some v => v*scale

def fields (b : ByteArray) : Option (List Int) := do
  let rep ← rawBits b 704 1
  guard (806+164*rep+12 ≤ b.size*8)
  return [field b 16 7 1,field b 23 10 1,field b 195 12 1,field b 207 4 1,
    field b 211 6 1,field b 217 5 1,field b 222 6 1,field b 657 16 1,
    field b (806+164*rep) 12 1,field b 541 14 10,field b 555 14 10]

def packets (path : String) : IO Unit := do
  let input ← IO.getStdin
  let b ← IO.FS.readBinFile path
  let mut i := 0
  let mut n := 0
  while i < b.size do
    unless i+2 ≤ b.size do throw (IO.userError "truncated length")
    let len := b[i]!.toNat*256 + b[i+1]!.toNat
    unless len ≥ 2 && i+len ≤ b.size do throw (IO.userError "bad boundary")
    let line ← input.getLine
    let some wanted := (line.trimAscii.toString.splitOn ",").mapM String.toInt?
      | throw (IO.userError "bad packet record")
    let actual := fields (b.extract i (i+len))
    unless actual == some wanted do throw (IO.userError s!"packet {n}: {actual} vs {wanted}")
    i := i+len
    n := n+1
  unless n > 0 && (← input.getLine).isEmpty do throw (IO.userError "coverage mismatch")
  IO.println n

/-- NC000101 prefix, offsets count from the two-byte subset length. -/
def decode (b : ByteArray) : Option Obs := do
  let rep ← rawBits b 704 1
  let sid := (← bits b 16 7)*1000 + (← bits b 23 10)
  let t ← bits b 657 16
  let p ← bits b 541 14
  let w ← bits b (806+164*rep) 12
  guard ((← bits b (785+164*rep) 12) = 2038)
  return ⟨sid, ((t:Int)-27315)*10, w*100, p*100⟩

def exactHit (q r : Obs) := q.id != r.id && q.t == r.t && q.w == r.w && q.p == r.p

def check (q own : Obs) (xs : List Obs) (n ids exactN exactIds donor sep : Nat) : Bool := Id.run do
  let found := xs.filter (fits q)
  let hits := found.filter (exactHit q)
  let far := !(close q.t own.t) && !(close q.w own.w) && !(close q.p own.p)
  return (xs.filter (fun r => r.id == q.id)) == [own] &&
    q.t != own.t && q.w != own.w && q.p != own.p &&
    found.length == n && (found.map Obs.id).eraseDups.length == ids &&
    hits.length == exactN && (hits.map Obs.id).eraseDups.length == exactIds &&
    (hits.map Obs.id).min?.getD 0 == donor && (if far then 1 else 0) == sep

def parse : List Int → Option (List Obs)
 | [] => some []
 | i::t::w::p::rest => do
    guard (0 ≤ i ∧ i ≤ 99999 ∧ p%100=0)
    return ⟨i.toNat,t,w,p⟩ :: (← parse rest)
 | _ => none
end Audit

open Audit
def main (args : List String) : IO Unit := do
  if let ["packets",path] := args then
    return ← packets path
  if !args.isEmpty then
    for path in args do
      IO.println (repr (decode (← IO.FS.readBinFile path)))
    return
  let input ← IO.getStdin
  let mut reports : List Obs := []
  let mut current : Int := -1
  let mut count := 0
  let mut passed := 0
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let some (stamp::mode::ns) := (line.trimAscii.toString.splitOn " ").mapM String.toInt?
      | throw (IO.userError "bad token")
    if mode == 0 then
      unless stamp > current do throw (IO.userError "out of order")
      current := stamp
      let some rs := parse ns | throw (IO.userError "bad reports")
      reports := rs
    else
      let n::ids::e::ei::donor::sep::rest := ns | throw (IO.userError "short query")
      let some [q,own] := parse rest | throw (IO.userError "bad pair")
      unless mode == 1 && current == stamp && [n,ids,e,ei,donor,sep].all (· >= 0) &&
          check q own reports n.toNat ids.toNat e.toNat ei.toNat donor.toNat sep.toNat do
        throw (IO.userError s!"mismatch at {stamp}, {q.id}")
      count := count+1
      if sep == 1 && ids == 1 && e == 1 then passed := passed+1
  if count == 0 then throw (IO.userError "empty")
  IO.println s!"{count} {passed}"
