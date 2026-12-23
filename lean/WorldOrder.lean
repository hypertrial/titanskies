import Lean

/-! The Latvia rule applied at any group length. Indexing starts at zero.
Order and country assignment come from the supplied ledger. -/
namespace WorldOrder

structure Report where
  ordinal : Nat
  sid : Nat
  t : Int
  w : Int
  p : Int
  deriving Repr

structure Query where
  sid : Nat
  t : Int
  w : Int
  p : Int

def compatible (q : Query) (r : Report) : Prop :=
  r.sid ≠ q.sid ∧ r.t ≥ 0 ∧ r.w ≥ 0 ∧ r.p ≥ 0 ∧
  (r.t-27315)*10 = q.t ∧ r.w*100 = q.w ∧ r.p*100 = q.p

instance (q : Query) (r : Report) : Decidable (compatible q r) := by
  unfold compatible; infer_instance

def predict (xs : Array Report) (i : Nat) (q : Query) : Bool :=
  if i > 0 ∧ i < xs.size ∧ i % 2 = 0 then
    match xs[i/2]? with
    | some r => decide (compatible q r)
    | none => false
  else false

/-- Characterization in one-based terms. This covers positive and negative verdicts. -/
theorem correct (xs : Array Report) (i : Nat) (q : Query) :
    predict xs i q = true ↔
      ∃ k : Nat, 1 < k ∧ i+1 = 2*k-1 ∧ i < xs.size ∧
        ∃ r, xs[k-1]? = some r ∧ compatible q r := by
  unfold predict
  constructor
  · intro h
    split at h
    · split at h
      · exact ⟨i/2+1, by omega, by omega, by omega, _, by simpa using ‹xs[i/2]? = some _›,
          of_decide_eq_true h⟩
      · contradiction
    · contradiction
  · rintro ⟨k,hk,hi,hb,r,hr,hm⟩
    rw [ite_eq_left (by omega),show i/2 = k-1 by omega,hr]
    exact decide_eq_true hm

theorem single_index (i a b : Nat) (ha : i+1 = 2*a-1) (hb : i+1 = 2*b-1) :
    a = b := by omega

def separated (q : Query) (r : Report) : Bool :=
  q.sid == r.sid && r.t >= 0 && r.w >= 0 && r.p >= 0 &&
    (r.t-27315)*10 != q.t && r.w*100 != q.w && r.p*100 != q.p

def readReports (ns : List Int) : Option (Array Report) := do
  let mut rest := ns
  let mut reports : Array Report := #[]
  for _ in [:ns.length/5] do
    let o::s::t::w::p::tail := rest | none
    guard (o ≥ 0 ∧ s ≥ 0 ∧ s ≤ 99999 ∧ -1 ≤ t ∧ t < 65535 ∧ -1 ≤ w ∧ w < 4095 ∧ -1 ≤ p ∧ p < 16383)
    if let some prev := reports.back? then guard (prev.ordinal < o.toNat)
    reports := reports.push ⟨o.toNat,s.toNat,t,w,p⟩
    rest := tail
  guard rest.isEmpty
  return reports

end WorldOrder

open WorldOrder

def main : IO Unit := do
  let stream ← IO.getStdin
  let mut key := (0,0)
  let mut xs : Array Report := #[]
  let mut totals : Std.TreeMap String (Nat × Nat) := {}
  let mut seen : Std.HashSet (Nat × Nat × Nat) := {}
  let mut used := false
  repeat
    let line ← stream.getLine
    if line.isEmpty then break
    let typ::day::first::len::fields := line.trimAscii.toString.splitOn " " | throw (IO.userError "bad line")
    let some [d,g,n] := [day,first,len].mapM String.toNat? | throw (IO.userError "bad key")
    if typ == "0" then
      unless (d > key.1 || (d == key.1 && g > key.2)) && (used || xs.isEmpty) do throw (IO.userError "group order")
      let some ns := fields.mapM String.toInt? | throw (IO.userError "bad field")
      let some rs := readReports ns | throw (IO.userError "malformed group")
      unless n > 0 && n == rs.size && (rs[0]?.map Report.ordinal) == some g do throw (IO.userError "bad extent")
      xs := rs
      key := (d,g)
      used := false
    else
      unless typ == "1" && key == (d,g) && n == xs.size do throw (IO.userError "wrong group")
      let [index,ord,s,t,w,p,result,edition,file,row,country] := fields | throw (IO.userError "bad query")
      let some [i,o,sid,releaseId,fileId,rowId] := [index,ord,s,edition,file,row].mapM String.toNat? | throw (IO.userError "bad position")
      let identity := (releaseId,fileId,rowId)
      if seen.contains identity then throw (IO.userError "duplicate release row")
      seen := seen.insert identity
      let some [temp,wind,pressure] := [t,w,p].mapM String.toInt? | throw (IO.userError "bad measurement")
      let some r := xs[i]? | throw (IO.userError "missing local record")
      let q : Query := ⟨sid,temp,wind,pressure⟩
      unless r.ordinal == o && separated q r do throw (IO.userError "not a triple disagreement")
      let hit := predict xs i q
      unless result == (if hit then "1" else "0") do throw (IO.userError s!"prediction drift {day} {file} {row}")
      let k := edition ++ "," ++ country
      let (a,b) := totals.getD k (0,0)
      totals := totals.insert k (a+1,b+hit.toNat)
      used := true
  unless used do throw (IO.userError "empty or unused group")
  for (k,v) in totals do IO.println s!"{k},{v.1},{v.2}"
