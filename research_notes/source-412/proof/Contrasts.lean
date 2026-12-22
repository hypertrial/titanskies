import Lean

-- Counts only. The coverage and truth of an observation are separate assumptions.
theorem net (both pOnly rOnly neither n : Int)
    (_ : n = both+pOnly+rOnly+neither) :
    (both+pOnly)-(both+rOnly) = pOnly-rOnly := by omega

theorem limits (pairedNet low high unknownPlus unknownMinus : Int)
    (a : 0 ≤ unknownPlus) (b : unknownPlus ≤ high)
    (c : 0 ≤ unknownMinus) (d : unknownMinus ≤ low) :
    pairedNet-low ≤ pairedNet+unknownPlus-unknownMinus ∧
    pairedNet+unknownPlus-unknownMinus ≤ pairedNet+high := by omega

theorem selected : (343:Int)-63 = 280 ∧ (343:Int)+63+13+21210=21629 := by decide
theorem bidirectional : (280:Int)-769022 < 0 ∧ (280:Int)+17028 > 0 := by decide
