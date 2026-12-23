import Lean

/-! Reconstruction for the fixed 399-byte Belgian WIS2 profile only. The caller
supplies the EBUM notices and the relevant station lines. Neither the WMO
dictionary nor inclusion in a particular production feed follows from this. -/
namespace Trace412

def expand {α : Type} (xs : List (α × α)) := xs.flatMap fun p => [p.1,p.2]

def slot {α : Type} (xs : List (α × α)) (i : Nat) :=
  xs[i/2]?.map fun p => if i%2 = 0 then p.1 else p.2

/-- A prefix copy of interleaved pairs predicts both measurements and nulls.
The index also agrees beyond the end of the stream. -/
theorem flatten_eq {α : Type} (xs : List (α × α)) (i : Nat) :
    (expand xs)[i]? = slot xs i := by
  induction xs generalizing i with
  | nil => simp [expand, slot]
  | cons a xs ih =>
    cases i with
    | zero => simp [expand, slot]
    | succ i =>
      cases i with
      | zero => simp [expand, slot]
      | succ i =>
        rw [show expand (a::xs) = a.1 :: a.2 :: expand xs from rfl]
        simp only [List.getElem?_cons_succ, ih, slot,
          show (i+1+1)/2=i/2+1 by omega, show (i+1+1)%2=i%2 by omega]

theorem earlier (i : Nat) (h : i > 0) : i / 2 < i := by omega

theorem no_fixed_donor (f : Nat → Nat) (s a b : Nat)
    (ha : f s = a) (hb : f s = b) (hne : a ≠ b) : False :=
  hne (ha.symm.trans hb)

/-- If output zero and output two both identify unique primary cells
at stations zero and one, the normalized stride is forced, even when
the allowed width and step have no upper bound. -/
theorem normalized_stride (offset step width : Nat)
    (first : 0 * step + offset = 0 * width)
    (third : 2 * step + offset = 1 * width) :
    offset = 0 ∧ width = 2 * step := by omega

/-- An exact certificate that every scaled value within a given error
budget rounds to the same whole percentage, excluding half ties. -/
theorem rounding (center err scale value reported : Int)
    (lo : (2*reported-1)*scale < 2*(center-err))
    (hi : 2*(center+err) < (2*reported+1)*scale)
    (bound : center-err ≤ value ∧ value ≤ center+err) :
    (2*reported-1)*scale < 2*value ∧ 2*value < (2*reported+1)*scale := by
  exact ⟨Int.lt_of_lt_of_le lo (by omega), Int.lt_of_le_of_lt (by omega) hi⟩

/-- Temperatures in thousandths C. For |x| ≤ 4 use the order-12
polynomial for exp (x/4) with stipulated remainder ≤ 3/13!, then raise the endpoints to the fourth power.
Only integer arithmetic is used. The analytic bound is external. -/
def humidity (t dew rh : Int) : Bool := Id.run do
  let a := 1767*243500*(dew-t)
  let b := 400*(243500+dew)*(243500+t)
  if b ≤ 0 || a < -b || a > b then return false
  let mut fact : Int := 1
  let mut poly : Int := 0
  for i in [:13] do
    if i > 0 then fact := fact*i
    poly := poly + (6227020800/fact) * a^i * b^(12-i)
  let err := 3*b^12
  let scale := (6227020800*b^12)^4
  return poly > err && (2*rh-1)*scale < 200*(poly-err)^4 && 200*(poly+err)^4 < (2*rh+1)*scale

example : humidity (-30400) 18250 4264 = true := by decide +kernel
example : humidity 6250 7920 112 = true := by decide +kernel
example : humidity 6250 7920 111 = false := by decide +kernel

abbrev Cell := Option Int
abbrev Triple := List Cell
def roster := [6414,6418,6434,6438,6439,6447,6455,6459,6464,6472,6477,6484,6494]

def bits (b : ByteArray) (start width : Nat) : Nat := Id.run do
  let mut v := 0
  for i in [start:start+width] do
    v := v*2 + (b[i/8]!.toNat >>> (7-i%8)) % 2
  return v

def cell (b : ByteArray) (start width : Nat) (base scale : Int) : Cell :=
  let v := bits b start width
  if v+1 = 2^width then none else some (((v:Int)-base)*scale)

def decode (b : ByteArray) : Option ((Nat × Nat) × (Triple × Triple)) := do
  guard (b.size = 399)
  guard (bits b 0 64 = 0x4255465200018f04 ∧ bits b 64 24 = 22 ∧ bits b 240 56 = 0x00000b00000100)
  guard (bits b 296 32 = 0xc196c760 ∧ bits b 328 32 = 0x00016200 ∧ bits b 3160 32 = 0x37373737)
  guard (bits b 88 64 = 0x0000e30000000000 ∧ bits b 152 40 = 0x0001270007)
  for off in [1139,1304,1376,1431,1477,1720,1772,1841,1895,1941,2045,2489,2660,2717,2764,3007,3038] do
    guard (bits b off 1 = 1)
  guard (bits b 1524 8 = 3 ∧ bits b 1619 8 = 3 ∧ bits b 2098 12 = 2038)
  guard (bits b 703 12 = 2026 ∧ bits b 715 4 = 12 ∧ bits b 730 6 = 0)
  for (j,p) in [(0,1),(1,3),(2,6),(3,12),(4,24)] do
    guard (bits b (2514+26*j) 12 = 2048-p)
  let d := bits b 719 6
  let h := bits b 725 5
  let sid := bits b 524 7 * 1000 + bits b 531 10
  guard (17 ≤ d ∧ d ≤ 23 ∧ h < 24 ∧ bits b 531 10 < 1000 ∧ sid ∈ roster)
  return (((d-17)*24+h,sid),
    ([cell b 1100 16 27315 10,cell b 2119 12 0 100,cell b 988 14 0 100],
     [cell b 3092 16 27315 10,cell b 3080 12 0 100,cell b 3057 14 0 100]))

def decimal (s : String) : Option Int := do
  let neg := s.startsWith "-"
  let str := if neg then (s.drop 1).toString else s
  let [a,b] := str.splitOn "." | none
  guard (0 < b.length ∧ b.length ≤ 3)
  let v := (← a.toNat?) * 1000 + (← b.toNat?) * 10^(3-b.length)
  return if neg then -(v:Int) else v

def readLine (line : String) : Option ((Nat × Nat) × Triple) := do
  let r := (line.splitOn "|").toArray
  guard (r.size = 329)
  let sid ← (r[0]!.takeEnd 5).toString.toNat?
  let d ← r[5]!.toNat?
  let h ← r[6]!.toNat?
  guard (sid ∈ roster ∧ r[0]! = (if sid = 6459 then "BEN00006459" else s!"BEM0000{sid}"))
  guard (r[3]! = "2026" ∧ r[4]! = "12" ∧ r[7]! = "00")
  guard (d ≥ 17 ∧ d ≤ 19 ∧ h < 24 ∧ r[6]!.length = 2 ∧ r[2]! = s!"2026-12-{d}T{r[6]!}:00:00")
  let mut vals := #[]
  for i in [11,41,23] do
    if r[i+3]! == "FM94_1" && r[i+4]! == "412" then
      guard (r[i+1]! = "" ∧ r[i+2]! = "" ∧ r[i+5]! = s!"WMO-0{sid}")
      vals := vals.push (some (← decimal r[i]!))
    else vals := vals.push none
  return (((d-17)*24+h,sid),vals.toList)

/-- Preserve the nominal amount separately from its original duration. -/
def rain (b : ByteArray) (i : Nat) := cell b (2526+26*i) 14 1 100

def headerOK (s : String) : Bool := Id.run do
  let fields := (s.splitOn "|").toArray
  if fields.size != 329 || fields[0]? != some "STATION" || fields[2]? != some "DATE" then return false
  for (i,key) in [(11,"temperature"),(17,"dew_point_temperature"),(23,"station_level_pressure"),
      (29,"sea_level_pressure"),(35,"wind_direction"),(41,"wind_speed"),(53,"precipitation"),(59,"relative_humidity")] do
    if fields[i]? != some key then return false
    for (j,suffix) in [(1,"Measurement_Code"),(2,"Quality_Code"),(3,"Report_Type"),(4,"Source_Code"),(5,"Source_Station_ID")] do
      if fields[i+j]? != some (key ++ "_" ++ suffix) then return false
  return true

def auxiliary (s : String) (sid : Nat) : Option (List Cell) := do
  let r := (s.splitOn "|").toArray
  let mut vals := #[]
  for i in [17,29,35,53] do
    if r[i+3]! == "FM94_1" && r[i+4]! == "412" then
      guard (r[i+1]! = "" ∧ r[i+2]! = "" ∧ r[i+5]! = s!"WMO-0{sid}")
      let val ← if i == 35 then (r[i]!.toNat?).map (fun n => (n:Int)*1000) else decimal r[i]!
      vals := vals.push (some val)
    else vals := vals.push none
  return vals.toList

def showVals (t : Triple) := String.intercalate "," (t.map fun x => (x.map toString).getD "")

/-- If two simultaneous candidates predict different values, at most
one can be an exact match to the observation. -/
theorem incompatible {α : Type} (x a b : α) (h : a ≠ b) : ¬ (x = a ∧ x = b) :=
  fun hx => h (hx.1.symm.trans hx.2)

def classify (pred priorPred stale own reading prior : List Nat) : String :=
  if prior != priorPred then "prior_miss"
  else if reading == pred then "changed_donor"
  else if reading == stale then "same_donor"
  else if reading == own then "named_station"
  else "other"

theorem switched_iff (pred priorPred stale own reading prior : List Nat) :
    classify pred priorPred stale own reading prior = "changed_donor" ↔
    prior = priorPred ∧ reading = pred := by
  by_cases a : prior = priorPred
  · by_cases b : reading = pred
    · simp [classify,a,b]
    · simp [classify,a,b]
      split <;> try decide
      split <;> decide
  · simp [classify,a]

def transition (s : String) : Option (String × String × String) := do
  let a := (s.trimAscii.toString.splitOn " ").toArray
  guard (a.size = 29 ∧ (a[0]! = "18" ∨ a[0]! = "21"))
  guard (a[1]!.length = 12 ∧ a[1]!.toNat?.isSome ∧ a[2]! ≠ "" ∧ a[3]! ≠ "")
  let j ← a[4]!.toNat?
  let sid ← a[5]!.toNat?
  let donor ← a[6]!.toNat?
  let prev ← a[7]!.toNat?
  let ids ← (a[8]!.splitOn ",").mapM String.toNat?
  let old ← (a[9]!.splitOn ",").mapM String.toNat?
  guard (ids.mergeSort = old.mergeSort ∧ ids.eraseDups.length = ids.length)
  guard (j ≥ 3 ∧ j%2 = 1 ∧ ids[j-1]? = some sid ∧ old[j-1]? = some sid)
  guard (ids[j/2]? = some donor ∧ old[j/2]? = some prev ∧ donor ≠ prev)
  let vs ← (a.extract 10 28).toList.mapM String.toNat?
  let pred := vs.take 3
  let priorPred := (vs.drop 3).take 3
  let stale := (vs.drop 6).take 3
  let own := (vs.drop 9).take 3
  guard (pred ≠ stale ∧ pred ≠ own ∧ stale ≠ own)
  let verdict := classify pred priorPred stale own ((vs.drop 12).take 3) (vs.drop 15)
  guard (verdict = a[28]!)
  return (s!"{a[0]!}/{a[1]!}/{a[2]!}/{a[3]!}/{sid}",a[0]!,verdict)

def checkTransitions : IO Unit := do
  let input ← IO.getStdin
  let mut seen : Std.HashSet String := {}
  let mut counts : Std.HashMap String Nat := {}
  repeat
    let s ← input.getLine
    if s.isEmpty then break
    let some (key,ed,verdict) := transition s | throw (IO.userError "bad permutation")
    if seen.contains key then throw (IO.userError "duplicate permutation")
    seen := seen.insert key
    let k := ed ++ "," ++ verdict
    counts := counts.insert k (counts.getD k 0 + 1)
  if seen.isEmpty then throw (IO.userError "empty input")
  for k in counts.keys.mergeSort do IO.println s!"{k},{counts.getD k 0}"

def highRow (s : String) : Option (String × Bool) := do
  let [edition,file,row,sid,donor,t,own,td,raw,rh,"D","3"] := s.trimAscii.toString.splitOn " " | none
  let [e,f,r,i,j] ← [edition,file,row,sid,donor].mapM String.toNat? | none
  let [a,b,c,d,v] ← [t,own,td,raw,rh].mapM String.toInt? | none
  guard ((e = 18 ∨ e = 21) ∧ f > 0 ∧ r > 1 ∧ i ≠ j ∧ c = d ∧ a < c ∧ v > 100000 ∧ v%1000 = 0)
  guard (humidity a c (v/1000))
  return (s!"{e}/{f}/{r}",decide (c ≤ b))

def checkHumidity : IO Unit := do
  let input ← IO.getStdin
  let mut seen : Std.HashSet String := {}
  let mut n := 0
  repeat
    let s ← input.getLine
    if s.isEmpty then break
    let some (k,ok) := highRow s | throw (IO.userError s!"bad humidity row {s.take 100}")
    if seen.contains k then throw (IO.userError "duplicate reading")
    seen := seen.insert k
    if ok then n := n+1
  if seen.isEmpty then throw (IO.userError "empty input")
  IO.println s!"{seen.size},{n}"

end Trace412
open Trace412

def main (args : List String) : IO Unit := do
  if args == ["--humidity"] then return ← checkHumidity
  if args == ["--order"] then return ← checkTransitions
  let [packets,lines] := args | throw (IO.userError "expected EBUM binary and station lines")
  let bs ← IO.FS.readBinFile packets
  unless bs.size == 154*13*399 do throw (IO.userError "incomplete capture")
  let mut reports : Std.HashMap (Nat × Nat) (Triple × Triple) := {}
  let mut inputs : Std.HashMap (Nat × Nat) ByteArray := {}
  for i in [:154*13] do
    let payload := bs.extract (i*399) ((i+1)*399)
    let some (k,v) := decode payload | throw (IO.userError s!"bad profile {i}")
    if reports.contains k then throw (IO.userError "duplicate notice")
    inputs := inputs.insert k payload
    reports := reports.insert k v
  let mut pub : Std.HashMap (Nat × Nat) Triple := {}
  let mut extras := #[0,0,0,0]
  let mut header := true
  let mut humid := 0
  let mut above := 0
  for s in ← IO.FS.lines lines do
    if header then
      unless headerOK s do throw (IO.userError "header")
      header := false
    else
      let some (k,v) := readLine s | throw (IO.userError s!"bad key or field {s.take 52}")
      if pub.contains k then throw (IO.userError "duplicate publication")
      let some i := roster.idxOf? k.2 | throw (IO.userError "unknown station")
      let some aux := auxiliary s k.2 | throw (IO.userError "bad control")
      let some localMsg := inputs[k]? | throw (IO.userError "missing local message")
      let some windMsg := inputs[(k.1,roster[i/2]!)]? | throw (IO.userError "wind message")
      let some rainMsg := inputs[(k.1,roster[i/5]!)]? | throw (IO.userError "rain message")
      let predictions := #[cell localMsg 1116 16 27315 10,cell localMsg 1002 14 0 100,
        cell windMsg (if i%2 == 0 then 2110 else 3071) 9 0 1000, rain rainMsg (i%5)]
      for j in [:4] do
        if aux[j]!.isSome then
          unless aux[j]! == predictions[j]! do throw (IO.userError s!"auxiliary mismatch {k} {j}")
          extras := extras.modify j (·+1)
      let r := (s.splitOn "|").toArray
      unless (r[62]! == "FM94_1" && r[63]! == "412") == v.all Option.isSome do
        throw (IO.userError "humidity presence drift")
      if let [some temp, some _, some _] := v then
        let some dew := decimal r[17]! | throw (IO.userError "dew")
        let some rh := r[59]!.toInt? | throw (IO.userError "humidity")
        for i in [17,59] do
          unless r[i+3]! == "FM94_1" && r[i+4]! == "412" && r[i+5]! == s!"WMO-0{k.2}" do
            throw (IO.userError "humidity input")
        unless r[60]! == "D" && humidity temp dew rh do throw (IO.userError "humidity mismatch")
        humid := humid+1
        if rh > 100 then
          unless r[61]! == "3" do throw (IO.userError "quality code drift")
          above := above+1
        else
          unless r[61]! == "" do throw (IO.userError "unexpected humidity quality code")
      pub := pub.insert k v
  unless extras == #[768,768,448,228] do throw (IO.userError s!"controls {extras}")
  unless pub.size == 816 do throw (IO.userError s!"coverage {pub.size}")
  unless humid == 448 && above == 20 do throw (IO.userError s!"humidity coverage {humid} {above}")
  let mut totals := (0,0,0,0,0)
  for hour in [:154] do
    let mut group := #[]
    for sid in roster do
      let some r := reports[(hour,sid)]? | throw (IO.userError "missing report")
      group := group.push r
    for i in [:13] do
      let sid := roster[i]!
      let some pred := slot group.toList i | throw (IO.userError "missing prediction")
      let row := pub[(hour,sid)]?
      let actual := row.getD [none,none,none]
      if hour < 72 then
        let (n,other,missing,misses,different) := totals
        if actual.all Option.isSome then
          let origins := group.toList.filter (fun pair => pair.1 == actual)
          unless actual == pred && origins.length == 1 && i%2 == 0 do throw (IO.userError "donor drift")
          let diff := (actual.zip group[i]!.1).all fun (a,b) => b.isSome && a != b
          totals := (n+1,other+(if i>0 then 1 else 0),missing,misses,different+diff.toNat)
        else
          unless actual == [none,none,none] do throw (IO.userError "partial publication")
          totals := (n,other,missing+(pred == actual).toNat,misses+(pred != actual).toNat,different)
      IO.println s!"{hour},{sid},{roster[i/2]!},{row.isSome.toNat},{showVals group[i]!.1},{showVals pred},{showVals actual}"
  unless totals == (448,384,432,56,313) do throw (IO.userError s!"outcome drift {totals}")
