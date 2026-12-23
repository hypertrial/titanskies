import CorrectionEvidence

/-! Specialization of the supplied NC000101 DX template to a length-prefixed
uncompressed GDAS subset. Offsets count bits from the first length byte. -/
namespace GdasEvidence

def get (raw size i w : Nat) : Nat := (raw / 2^(size*8-i-w)) % 2^w

def clock (raw size i : Nat) : List Nat :=
  [get raw size i 12, get raw size (i+12) 4, get raw size (i+16) 6,
   get raw size (i+22) 5, get raw size (i+27) 6]

def windOffset (raw size : Nat) := 797 + 164 * get raw size 704 1

/-- Delayed replication of gusts, precipitation, clouds, drift, weather and ground data. -/
def bulletin (raw size : Nat) :=
  let step := fun i w n fixed => i + w + n * get raw size i w + fixed
  let i := step (windOffset raw size + 30) 8 33 48
  let i := step i 8 26 74
  let i := step i 8 29 0
  let i := step i 8 31 0
  let i := step i 1 45 6
  let i := step i 1 31 0
  step i 1 29 16

def delay (stamp receipt : List Nat) (minutes : Nat) : Bool :=
  match stamp, receipt with
  | [y,m,d,h,mi], [yr,mr,dr,hr,mr'] =>
    decide (y = yr ∧ m = mr ∧ 60*(24*d+h)+mi+minutes = 60*(24*dr+hr)+mr')
  | _, _ => false

def verify (raw size sid sequence : Nat) (stamp receipt : List Nat) (ddhhmm suffix : Nat)
    (values : List (Option Int)) : Bool :=
  let i := bulletin raw size
  let pad := get raw size (i+250) 8
  let wind := windOffset raw size
  let block := get raw size 16 7
  let number := get raw size 23 10
  decide (raw < 2^(8*size) ∧ get raw size 0 16 = size ∧
    i+258+pad = 8*size ∧ pad ≤ 15 ∧
    ((sid = 0 ∧ (block = 127 ∨ number = 1023)) ∨
     (sid > 0 ∧ block < 100 ∧ number < 1000 ∧ sid = block*1000 + number)) ∧
    get raw size i 32 = sequence ∧
    clock raw size 195 = stamp ∧ clock raw size (i+214) = receipt ∧
    get raw size (i+32) 80 = 346268537351876166959698 ∧
    get raw size (i+112) 48 = ddhhmm ∧
    get raw size (i+160) 48 = (if suffix = 0 then 2^48-1 else suffix) ∧
    Source412Evidence.quartet (get raw size 657 16) (get raw size (wind+9) 12)
      (get raw size wind 9) (get raw size 541 14) = values)

theorem wind_layout (raw size : Nat) : windOffset raw size = 797 ∨ windOffset raw size = 961 := by
  have h : get raw size 704 1 < 2 := Nat.mod_lt _ (by decide)
  unfold windOffset
  omega

/-- A successful length check puts every delayed replication read inside the supplied subset. -/
theorem layout (raw size : Nat) (h : bulletin raw size + 258 ≤ size * 8) :
    windOffset raw size + 21 ≤ bulletin raw size ∧ bulletin raw size + 247 ≤ size * 8 := by
  unfold bulletin at *
  simp only at *
  omega
example : delay [2026,12,19,5,0] [2026,12,19,6,35] 95 = true := by decide
example : delay [2026,12,19,5,0] [2026,12,19,6,35] 94 = false := by decide
end GdasEvidence
