import Lean

/-! Conditional checks for the two packed wind fields. The mapping from bits to
fields, input framing, and station identity are external assumptions. -/
namespace SigmaIndependent

def wind (speed direction : Nat) (publishedSpeed publishedDirection : Int) : Prop :=
  speed < 4095 ∧ direction < 511 ∧
  publishedSpeed = (speed : Int) * 100 ∧ publishedDirection = (direction : Int) * 1000

instance (s d : Nat) (ps pd : Int) : Decidable (wind s d ps pd) := by
  unfold wind
  infer_instance

theorem speed_unique (s₁ s₂ : Nat) (d₁ d₂ : Nat) (ps pd : Int)
    (h₁ : wind s₁ d₁ ps pd) (h₂ : wind s₂ d₂ ps pd) : s₁ = s₂ ∧ d₁ = d₂ := by
  unfold wind at h₁ h₂
  omega

theorem missing_rejected (s d : Nat) (ps pd : Int)
    (h : wind s d ps pd) : s ≠ 4095 ∧ d ≠ 511 := by
  unfold wind at h
  omega

example : wind 301 127 30100 127000 := by decide
example : ¬ wind 4095 127 409500 127000 := by decide
example : ¬ wind 301 511 30100 511000 := by decide
end SigmaIndependent

namespace SigmaIndependent

/-- Big-endian bytes and number of trailing bits, supplied by the table walker. -/
def extract (bytes pad width : Nat) : Nat := bytes / 2^pad % 2^width

theorem extract_bounded (bytes pad width : Nat) : extract bytes pad width < 2^width :=
  Nat.mod_lt _ (by exact Nat.pow_pos (by decide))

def station (bytes pad sid : Nat) : Bool :=
  let v := extract bytes pad 17
  pad < 8 && v / 1024 < 100 && v % 1024 < 1000 && v / 1024 * 1000 + v % 1024 == sid

/-- Code 008023, pressure, direction, speed, temperature, humidity and reset.
The surrounding descriptor interpretation and location of this slice are trusted. -/
def packed (bytes pad : Nat) (pw pd : Int) : Bool :=
  let v := extract bytes pad 70
  let d := v / 2^41 % 512
  let w := v / 2^29 % 4096
  pad < 8 && v / 2^64 == 9 && v % 64 == 63 && decide (wind w d pw pd)

theorem packed_sound (bytes pad : Nat) (pw pd : Int) (h : packed bytes pad pw pd = true) :
    let v := extract bytes pad 70
    v / 2^64 = 9 ∧ v % 64 = 63 ∧ wind (v / 2^29 % 4096) (v / 2^41 % 512) pw pd := by
  simp [packed] at h
  exact ⟨h.1.1.2,h.1.2,h.2⟩

end SigmaIndependent
