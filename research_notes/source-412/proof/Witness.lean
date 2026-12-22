import Lean

-- The equations encode i*stride + offset = j*width + k.
theorem lg (s d w : Int) (a : 14*s+d=2*w+4)
    (b : 23*s+d=4*w+3) (c : 24*s+d=4*w+4) :
    s=1 ∧ d=0 ∧ w=5 := by omega

theorem mx (s d w : Int) (a : 44*s+d=8*w+4)
    (b : 24*s+d=4*w+4) (c : 58*s+d=11*w+3) :
    s=1 ∧ d=0 ∧ w=5 := by omega

-- For a strict threshold, adding the same amount to both sides preserves it.
theorem threshold (x t delta : Int) : x + delta > t + delta ↔ x > t := by omega
