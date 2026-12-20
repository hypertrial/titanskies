import Std

/-! Exact scaled integers; overflow is depth, before division by DT. -/
namespace Baker

def excess (pre cap : Int) : Int := max 0 (pre - cap)
def iceAfter (pre cap ice : Int) : Int := ice - excess pre cap
def layerAfter (pre cap layers : Int) : Int := layers - excess pre cap

theorem excess_nonneg (pre cap : Int) : 0 ≤ excess pre cap := by simp only [excess]; omega
theorem conservation (pre cap layers : Int) :
    layerAfter pre cap layers + excess pre cap = pre + (layers - pre) := by
  simp [layerAfter]; omega

theorem conditional_cap (pre cap layers : Int) (h : layers = pre) :
    layerAfter pre cap layers = min pre cap := by
  subst layers
  simp only [layerAfter, excess]
  omega

theorem ice_nonnegative (pre cap ice : Int) (h : excess pre cap ≤ ice) :
    0 ≤ iceAfter pre cap ice := by simp [iceAfter]; omega

theorem overflow_cap_monotone (pre cap₁ cap₂ : Int) (h : cap₁ ≤ cap₂) :
    excess pre cap₂ ≤ excess pre cap₁ := by
  simp only [excess]; omega

theorem saturated (pre cap : Int) (h : cap ≤ pre) : excess pre cap = pre - cap := by
  simp only [excess]; omega

/-- Residual is the signed closure error for a step. -/
structure BalanceStep where
  before : Int
  input : Int
  after : Int
  overflow : Int
  residual : Int

def consistent (s : BalanceStep) : Prop :=
  s.after + s.overflow = s.before + s.input + s.residual

def inputs : List BalanceStep → Int
  | [] => 0
  | s :: ss => s.input + inputs ss
def outputs : List BalanceStep → Int
  | [] => 0
  | s :: ss => s.overflow + outputs ss
def residuals : List BalanceStep → Int
  | [] => 0
  | s :: ss => s.residual + residuals ss

def chain : Int → List BalanceStep → Int → Prop
  | start, [], finish => finish = start
  | start, s :: ss, finish => s.before = start ∧ consistent s ∧ chain s.after ss finish

theorem telescoping (start finish : Int) (ss : List BalanceStep)
    (h : chain start ss finish) :
    finish + outputs ss = start + inputs ss + residuals ss := by
  induction ss generalizing start with
  | nil => simp [chain] at h; simp [outputs, inputs, residuals, h]
  | cons s ss ih =>
    simp only [chain] at h
    have tail := ih s.after h.2.2
    simp only [outputs, inputs, residuals]
    unfold consistent at h
    omega

/-- Paired arms with identical initial storage and total supply. -/
theorem shifted_storage (start low high : Int) (xs ys : List BalanceStep)
    (hx : chain start xs low) (hy : chain start ys high)
    (same : inputs xs = inputs ys) :
    high - low = outputs xs - outputs ys + (residuals ys - residuals xs) := by
  have := telescoping start low xs hx
  have := telescoping start high ys hy
  omega

structure Trace where
  pre : Int
  cap : Int
  ice : Int
  layers : Int
  iceOut : Int
  layersOut : Int
  post : Int
  overflow : Int
  tolerance : Int

def close (a b tolerance : Int) : Prop :=
  -tolerance ≤ a - b ∧ a - b ≤ tolerance

def valid (t : Trace) : Prop :=
  0 ≤ t.pre ∧ 0 < t.cap ∧ 0 ≤ t.ice ∧ 0 ≤ t.layers ∧
  0 ≤ t.iceOut ∧ 0 ≤ t.layersOut ∧ 0 ≤ t.post ∧ 0 ≤ t.overflow ∧
  0 ≤ t.tolerance ∧ excess t.pre t.cap ≤ t.ice ∧
  close t.pre t.layers t.tolerance ∧
  close t.post t.layersOut t.tolerance ∧
  close t.overflow (excess t.pre t.cap) t.tolerance ∧
  close t.iceOut (iceAfter t.pre t.cap t.ice) t.tolerance ∧
  close t.post (min t.pre t.cap) t.tolerance ∧
  close (t.post + t.overflow) t.pre t.tolerance ∧
  close (t.layers - t.layersOut) (excess t.pre t.cap) t.tolerance

instance (t : Trace) : Decidable (valid t) := by
  unfold valid close; infer_instance

def check (t : Trace) : Bool := decide (valid t)
theorem check_correct (t : Trace) : check t = true ↔ valid t := by simp [check]

def parseInt (s : String) : Option Int :=
  if s.startsWith "+" then
    let digits := (s.drop 1).toString
    if !digits.isEmpty && digits.toList.all Char.isDigit then digits.toInt? else none
  else s.toInt?

-- Inputs alternate overflow depth (mm) and area (m²) at one common scale.
def weighted : List Int → Option Int
  | [] => some 0
  | d :: a :: rest => do
    if d < 0 || a ≤ 0 then none else return d * a + (← weighted rest)
  | _ => none

def roundedVolume (raw scale target : Int) : Prop :=
  let divisor := 1000 * scale * scale
  (2 * target - 1) * divisor < 2 * raw ∧ 2 * raw < (2 * target + 1) * divisor

instance (r s t : Int) : Decidable (roundedVolume r s t) := by
  unfold roundedVolume; infer_instance

theorem unique_volume (r s a b : Int) (h : 0 < s)
    (ha : roundedVolume r s a) (hb : roundedVolume r s b) : a = b := by
  have pos : 0 < 1000 * s * s := Int.mul_pos (Int.mul_pos (by decide) h) h
  unfold roundedVolume at ha hb
  dsimp only at ha hb
  have le : ∀ x y : Int, (2*x-1)*(1000*s*s) < (2*y+1)*(1000*s*s) → x ≤ y := by
    intro x y hxy
    apply Classical.byContradiction
    intro hn
    have := Int.mul_le_mul_of_nonneg_right (show 2*y+1 ≤ 2*x-1 by omega) (Int.le_of_lt pos)
    omega
  exact Int.le_antisymm (le a b (Int.lt_trans ha.1 hb.2)) (le b a (Int.lt_trans hb.1 ha.2))

def volumeVerdict (tokens : List String) : String :=
  match tokens.mapM parseInt with
  | some (scale :: target :: ds) =>
    match weighted ds with
    | some raw => if !ds.isEmpty && scale > 0 && decide (roundedVolume raw scale target) then "PASS" else "FAIL"
    | none => "FAIL"
  | _ => "FAIL"

-- Exact budget of one dry step, evaluated over the observed binary values.
def budgetVerdict (tokens : List String) : String :=
  match tokens.mapM parseInt with
  | some [start, snow, finish, flow, tol] =>
    if start ≥ 0 ∧ snow ≥ 0 ∧ finish ≥ 0 ∧ flow ≥ 0 ∧ tol ≥ 0 ∧
       -(tol) ≤ finish + flow - (start + snow) ∧ finish + flow - (start + snow) ≤ tol
    then "PASS" else "FAIL"
  | _ => "FAIL"

-- An hour is encoded as 0 when ineligible, otherwise 1 + qualifying cells.
def screenVerdict (tokens : List String) : String := Id.run do
  if tokens.length != 17544 then return "FAIL"
  let mut eligible := 0
  let mut hits := 0
  let mut cells := 0
  let mut run := 0
  let mut longest := 0
  for s in tokens do
    let some n := s.toNat? | return "FAIL"
    if n > 0 then eligible := eligible + 1
    if n > 1 then
      hits := hits + 1
      cells := cells + (n - 1)
      run := run + 1
      longest := max longest run
    else
      run := 0
  return if eligible == 10474 && hits == 7261 && cells == 19666 && longest == 253 then "PASS" else "FAIL"

def verdict (tokens : List String) : String :=
  match tokens.mapM parseInt with
  | some [pre, cap, ice, layers, iceOut, layersOut, post, overflow, tolerance] =>
    if check ⟨pre, cap, ice, layers, iceOut, layersOut, post, overflow, tolerance⟩ then "PASS" else "FAIL"
  | _ => "FAIL"

end Baker

def main : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let tokens := (line.map (fun c => if c.isWhitespace then ' ' else c)).splitOn " " |>.filter (fun t => !t.isEmpty)
    stdout.putStrLn <| match tokens with
      | "S" :: rest => Baker.screenVerdict rest
      | "B" :: rest => Baker.budgetVerdict rest
      | "V" :: rest => Baker.volumeVerdict rest
      | _ => Baker.verdict tokens
