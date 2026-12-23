import Lean

namespace OrderAudit
structure Triple where
  t : Int
  w : Int
  p : Int
  deriving DecidableEq, Repr

def decimal (s : String) : Option Int := do
  let neg := s.startsWith "-"
  let str := if neg then (s.drop 1).toString else s
  let [a,b] := str.splitOn "." | none
  guard (b.length ≤ 3 ∧ a.length > 0 ∧ b.length > 0)
  let v := (← a.toNat?) * 1000 + (← b.toNat?) * 10^(3-b.length)
  return if neg then -(v:Int) else v

def readRow (sid stamp : String) (s : String) : Option Triple := do
  let row := s.splitOn "|"
  guard (row.length = 329 ∧ row[2]? = some stamp ∧ row[0]? = some ("LGM000" ++ sid))
  for i in [11,41,23] do
    guard ((row.drop (i+1)).take 5 = ["","","FM94_1","412","WMO-" ++ sid])
  return ⟨← decimal (← row[11]?),← decimal (← row[41]?),← decimal (← row[23]?)⟩

def predicted (xs : List Triple) (index : Nat) := xs[index / 2]?

theorem odd_position (xs : List Triple) (i : Nat) :
    predicted xs (2*i) = xs[i]? := by
  unfold predicted
  rw [show 2*i/2=i by omega]

theorem earlier (i : Nat) (h : 0 < i) : i / 2 < i := by omega

def verify (xs : List Triple) (index : Nat) (q : Triple) : Bool :=
  decide (xs.length = 26 ∧ index < 26 ∧ index % 2 = 0 ∧ predicted xs index = some q)

theorem sound (xs : List Triple) (index : Nat) (q : Triple)
    (h : verify xs index q = true) :
    ∃ i < 13, index = 2*i ∧ xs[i]? = some q := by
  unfold verify at h
  have h := of_decide_eq_true h
  unfold predicted at h
  exact ⟨index/2, by omega, by omega, h.2.2.2⟩

def parse : List Int → Option (List Triple)
 | [] => some []
 | t::w::p::rest => do return ⟨(t-27315)*10,w*100,p*10⟩ :: (← parse rest)
 | _ => none

end OrderAudit

open OrderAudit
def main : IO Unit := do
  let input ← IO.getStdin
  let mut count := 0
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let [sid,stamp,pos,values] := line.trimAscii.toString.splitOn " " | throw (IO.userError "bad header")
    let some index := pos.toNat? | throw (IO.userError "bad index")
    let some raw := (values.splitOn ",").mapM String.toInt? | throw (IO.userError "bad integer")
    let some xs := parse raw | throw (IO.userError "bad triples")
    let some q := readRow sid stamp (← input.getLine) | throw (IO.userError s!"bad PSV {sid} {stamp}")
    unless verify xs index q do throw (IO.userError s!"bad prediction {sid} {stamp}")
    count := count+1
  if count == 0 then throw (IO.userError "empty")
  IO.println count
