import Lean

namespace Sigma412

/-- Adding a constant to all samples leaves centered sum of squares invariant.
The center can be the mean. Use scaled integers to represent rational inputs. -/
def scatter (xs : List Int) (center : Int) : Int :=
  (xs.map (fun x => (x-center)^2)).sum

theorem translation (xs : List Int) (center offset : Int) :
    scatter (xs.map (· + offset)) (center + offset) = scatter xs center := by
  unfold scatter
  have cancel : ∀ x : Int, x + offset - (center + offset) = x - center := by intro x; omega
  simp [List.map_map, Function.comp_def, cancel]

/-- A direct copy of a primary on the tenth-degree grid cannot create a
hundredth off that grid, regardless of which station was selected. -/
theorem excludes_primary (v : Int) (off : v % 100 ≠ 0) :
    ¬ ∃ k : Int, v = 100*k := by
  rintro ⟨k, hk⟩
  omega

theorem even_slot (k : Nat) : (2*k+1)/2 = k ∧ (2*k+1)%2 = 1 := by omega

theorem no_grid_match (xs : List Int) (v : Int)
    (grid : ∀ x ∈ xs, x % 10 = 5) (off : v % 100 ≠ 0) :
    v ∉ xs.map (fun x => (x-27315)*10) := by
  intro h
  obtain ⟨x, hx, hv⟩ := List.mem_map.mp h
  specialize grid x hx
  omega

def roster : Array Nat := #[26422,26229,26346,26429,26544,26424,26348,26425,26313,26406,26324,26403,26335,
  26446,26238,26416,26326,26435,26318,26314,26551,26421,26436,26339,26503,26447]

def get (b : ByteArray) (i w : Nat) : Nat := Id.run do
  let mut v := 0
  for j in [i:i+w] do
    v := v*2 + (b[j/8]!.toNat >>> (7-j%8))%2
  return v

def field (b : ByteArray) (i w : Nat) : Int :=
  let v := get b i w
  if v+1 = 2^w then -1 else v

/-- Only the pinned version-16 307096 layout, with 26 uncompressed subsets.
Offsets, table interpretation and the fixed replication layout are assumptions. -/
def decode (b : ByteArray) (j : Nat) : Option (Array (List Int)) := do
  guard (b.size == 8490 && get b 0 128 == 0x4255465200212a040000160000ec0000)
  let d := get b 208 8
  let h := get b 216 8
  let rev := get b 128 8
  guard (rev <= 1 && d > 0 && d <= 31 && h < 24 && get b 136 72 == 0x00000000100007ea0c)
  guard (get b 224 128 == 0x000000000a00001a80c760000020fe00)
  guard (get b (352+26*2597) 46 == 0x37373737)
  let mut rows := #[]
  for i in [:26] do
    let a := 352+i*2597
    let sid := get b a 7 * 1000 + get b (a+7) 10
    guard (sid == roster[i]! && get b (a+179) 12 == 2026 && get b (a+191) 4 == 12)
    guard (get b (a+195) 6 == d && get b (a+201) 5 == h && get b (a+206) 6 == 0)
    guard (get b (a+2482) 12 == 2038 && get b (a+2494) 6 == 9 && get b (a+2558) 6 == 63)
    let cols := [(576,16),(1562,12),(1553,9),(464,14),(608,7),
                 (2535,16),(2523,12),(2514,9),(2500,14),(2551,7)]
    let vals := cols.map fun (p,w) => field b (a+p) w
    rows := rows.push ([j,d,h,rev,i+1,sid].map Int.ofNat ++ vals)
  return rows

/-- Conditional only. Code 9 labels a statistic. Raw subtraction is a
candidate publication transform, not the physical conversion of a spread. -/
def candidate (raw : Nat) : Option Int :=
  if raw < 65535 then some ((Int.ofNat raw - 27315)*10) else none

theorem tiny_iff (raw : Nat) : (∃ v, candidate raw = some v ∧ 0 ≤ v ∧ v < 1000) ↔
    27315 ≤ raw ∧ raw < 27415 := by
  unfold candidate
  split <;> simp <;> omega

def historical (s : String) : Option (List Bool) := do
  let pos::sid::donor::v::t::dt::pp::linked::prevT::prevW::prevP::dw::dp::temps ← (s.splitOn " ").mapM String.toInt?
    | none
  guard (pos > 0 && pos <= 26 && pos%2 == 0 && pp == 0 && (linked == 0 || linked == 1))
  guard (sid == Int.ofNat roster[pos.toNat-1]! && donor == Int.ofNat roster[pos.toNat/2-1]!)
  guard ((t == -1 || (t >= 0 && t%10 == 5)) && (dt == -1 || (dt >= 0 && dt%10 == 5)))
  guard (linked == 0 || (pos > 2 && dt >= 0 && dw >= 0 && dp >= 0 &&
    prevT == (dt-27315)*10 && prevW == dw*100 && prevP == dp*100))
  guard (temps == [-1] || (temps.length == 26 && temps[pos.toNat-1]? == some t &&
    temps[pos.toNat/2-1]? == some dt))
  let grid := temps.length == 26 && temps.all fun x => x >= 0 && x%10 == 5
  return [true, v >= 0 && v < 1000, v%100 != 0, t >= 0 && v == (t-27315)*10,
    linked == 1, linked == 1 && v >= 0 && v < 1000, v < 0, grid && v%100 != 0]

end Sigma412

def main (args : List String) : IO Unit := do
  let [mode,path] := args | throw (IO.userError "raw|history path")
  if mode == "history" then
    let mut totals := Array.replicate 8 0
    for line in ← IO.FS.lines path do
      let some flags := Sigma412.historical line | throw (IO.userError s!"bad history {line}")
      for flag in flags, i in [:8] do
        if flag then totals := totals.modify i (·+1)
    if totals[0]! == 0 then throw (IO.userError "empty")
    IO.println totals
    return
  let data ← IO.FS.readBinFile path
  unless mode == "raw" && data.size > 0 && data.size % 8490 == 0 do throw (IO.userError "framing")
  for i in [:data.size/8490] do
    let some rows := Sigma412.decode (data.extract (8490*i) (8490*i+8490)) i | throw (IO.userError s!"frame {i}")
    for row in rows do IO.println (String.intercalate " " (row.map toString))
