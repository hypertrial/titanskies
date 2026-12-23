import Std

/-! Error envelopes after scaling to integers. The decoder supplies the step,
clipping flags and local rounding bounds. No claim about a producer's FPU. -/
namespace FireBounds

theorem packed (v center half : Int) (h : -half ≤ v - center ∧ v - center ≤ half) :
    center - half ≤ v ∧ v ≤ center + half := by omega

theorem clipLower (v center half : Int) (hv : 0 ≤ v) (hi : v ≤ center + half) :
    min 0 (center - half) ≤ v ∧ v ≤ center + half := by omega

theorem clipUpper (v center half largest : Int) (hv : v ≤ largest) (lo : center - half ≤ v) :
    center - half ≤ v ∧ v ≤ max largest (center + half) := by omega

theorem two_roundings (a b truth ea eb : Int)
    (ha : -ea ≤ a - truth ∧ a - truth ≤ ea)
    (hb : -eb ≤ b - truth ∧ b - truth ≤ eb) :
    -(ea + eb) ≤ a - b ∧ a - b ≤ ea + eb := by omega

theorem errors_sum (errors : List Int) (bound : Int)
    (h : ∀ e ∈ errors, -bound ≤ e ∧ e ≤ bound) :
    -(errors.length * bound) ≤ errors.sum ∧ errors.sum ≤ errors.length * bound := by
  induction errors with
  | nil => simp
  | cons e es ih =>
    have he := h e (by simp)
    have ht := ih (fun a ha => h a (by simp [ha]))
    simp only [List.sum_cons, List.length_cons, Int.natCast_add, Int.natCast_one,
      Int.add_mul, Int.one_mul]
    omega

/-- Conservative n-term budget for n-1 addition errors, plus two rounded
means. Each local error and both mean errors require independent bounds. -/
theorem mean_envelope (errors : List Int) (bound a b truth ea eb total : Int)
    (hb : 0 ≤ bound)
    (he : ∀ e ∈ errors, -bound ≤ e ∧ e ≤ bound)
    (ha : -ea ≤ a - truth ∧ a - truth ≤ ea)
    (hc : -eb ≤ b - truth ∧ b - truth ≤ eb)
    (ht : total = (errors.length + 1 : Int) * a + errors.sum) :
    let n := (errors.length + 1 : Int)
    n * (b - (ea + eb + bound)) ≤ total ∧ total ≤ n * (b + (ea + eb + bound)) := by
  have h := errors_sum errors bound he
  have r := two_roundings a b truth ea eb ha hc
  have hn : (0:Int) ≤ errors.length + 1 := by omega
  have l := Int.mul_le_mul_of_nonneg_left r.1 hn
  have u := Int.mul_le_mul_of_nonneg_left r.2 hn
  dsimp only
  simp only [Int.mul_sub, Int.mul_add, Int.mul_neg, Int.add_mul, Int.one_mul] at l u ht ⊢
  omega

end FireBounds
