"""Verification conditions for the layered SNOWWATER overflow block."""

import math
import struct
import subprocess
from fractions import Fraction
from pathlib import Path

import z3

LEAN = Path(__file__).resolve().parents[2] / "lean/.lake/build/bin/titanskies_baker"
F32 = z3.Float32()
# A frozen, narrow translation of the straight-line Fortran branch. The
# source check also fixes the guard, array indices, and resummation order.
CAP = (
    "if(sneqv>parameters%swe_limit)then",
    "bdsnow=snice(0)/dzsnso(0)",
    "snoflow=(sneqv-parameters%swe_limit)",
    "snice(0)=snice(0)-snoflow",
    "dzsnso(0)=dzsnso(0)-snoflow/bdsnow",
    "snoflow=snoflow/dt",
    "endif",
    "if(isnow<0)then",
    "sneqv=0.",
    "doiz=isnow+1,0",
    "sneqv=sneqv+snice(iz)+snliq(iz)",
    "enddo",
    "endif",
)


def cap_lines(source: str) -> tuple[int, int]:
    statements = [(i, "".join(line.split("!")[0].lower().split())) for i, line in enumerate(source.splitlines())]
    code = [(i, s) for i, s in statements if s]
    starts = [i for i, (_, s) in enumerate(code) if s == CAP[0]]
    if len(starts) != 1:
        raise ValueError("Expected exactly one SNOWWATER cap branch")
    block = code[starts[0] : starts[0] + len(CAP)]
    if tuple(s for _, s in block) != CAP:
        raise ValueError("Unreviewed SNOWWATER operations")
    return block[0][0], block[-1][0]


def transition(pre, cap, ice, liquid, depth, dt, zero):
    """Same ordered operations for mathematical reals and IEEE binary32."""
    active = pre > cap
    # Interpret the five pinned assignments in program order. Only the two
    # operators and the variables in this reviewed block are supported.
    env = {"sneqv": pre, "parameters%swe_limit": cap, "snice(0)": ice[-1], "dzsnso(0)": depth, "dt": dt}

    def expression(rhs):
        if rhs.startswith("("):
            return expression(rhs[1:-1])
        for op in ("-", "/"):
            if op in rhs:
                lhs, rest = rhs.split(op, 1)
                x, y = env[lhs], expression(rest)
                return x - y if op == "-" else x / y
        return env[rhs]

    for line in CAP[1:6]:
        name, rhs = line.split("=")
        env[name] = expression(rhs)
    bottom = z3.If(active, env["snice(0)"], ice[-1])
    thickness = z3.If(active, env["dzsnso(0)"], depth)
    rate = z3.If(active, env["snoflow"], zero)
    post = zero
    for solid, water in zip([*ice[:-1], bottom], liquid, strict=True):
        post = (post + solid) + water
    return bottom, thickness, rate, post


def prove() -> None:
    pre, cap, higher, dt, depth = z3.Reals("pre cap higher dt depth")
    ice = z3.Reals("i1 i2 i3")
    liquid = z3.Reals("w1 w2 w3")
    mass = sum(ice + liquid)
    excess = z3.If(pre > cap, pre - cap, 0)
    bottom, dz, rate, post = transition(pre, cap, ice, liquid, depth, dt, z3.RealVal(0))
    assumptions = [pre >= 0, cap > 0, higher >= cap, dt > 0, depth > 0, ice[-1] > 0, excess <= ice[-1], *(v >= 0 for v in ice + liquid)]
    checks = {
        "layer balance": post + rate * dt == mass,
        "excess": rate * dt == excess,
        "physical layer": z3.And(bottom >= 0, dz >= 0, dz <= depth, bottom * depth == ice[-1] * dz),
        "cap with mismatch": post == z3.If(pre > cap, cap, pre) + (mass - pre),
        "cap monotonicity": transition(pre, higher, ice, liquid, depth, dt, z3.RealVal(0))[2] <= rate,
    }
    solver = z3.SolverFor("QF_NRA")
    solver.set(timeout=10000)
    solver.add(*assumptions)
    if solver.check() != z3.sat:
        raise RuntimeError("Preconditions not witnessed")
    for name, claim in checks.items():
        solver.push()
        solver.add(z3.Not(claim))
        if solver.check() != z3.unsat:
            raise RuntimeError(f"Unproved: {name}")
        solver.pop()
    # Negative control: retained liquid added after the last SWE update.
    solver.add(pre == cap, mass == cap + 1, post > cap)
    if solver.check() != z3.sat:
        raise RuntimeError("Expected a counterexample to the unconditional cap")


def prove_binary32() -> None:
    """Universal bounded FP claims, including the actual rate division."""
    p, c, h, i = z3.FPs("pre limit raised bottom", F32)
    zero = z3.FPVal(0, F32)
    dt = z3.FPVal(3600, F32)
    bottom, _, rate, _ = transition(p, c, [i], [zero], z3.FPVal(10, F32), dt, zero)
    solver = z3.SolverFor("QF_FP")
    solver.set(timeout=60000)
    solver.add(p >= 4900, p <= 5500, c >= 5000, c <= 5100, c <= h, h <= 5100, i >= 3000, i <= 5500)
    if solver.check() != z3.sat:
        raise RuntimeError("Empty floating-point domain")

    def depth(limit):
        return z3.If(p > limit, p - limit, zero)

    for name, claim in [
        ("nonnegative finite flow and positive bottom ice", z3.And(rate >= 0, rate < 1, z3.Implies(p > c, rate > 0), bottom > 0)),
        ("monotone excess before division", depth(h) <= depth(c)),
        ("endpoint rate comparison", depth(5100) / dt <= depth(5000) / dt),
    ]:
        solver.push()
        solver.add(z3.Not(claim))
        result = solver.check()
        if result != z3.unsat:
            raise RuntimeError(f"FP proof {name}: {result}")
        solver.pop()


def real32(bits: int) -> float:
    x = struct.unpack(">f", bits.to_bytes(4, "big"))[0]
    if not math.isfinite(x):
        raise ValueError("Nonfinite Fortran trace")
    return x


def check_trace(before: str, after: str, cap_mm: int, overflow: float, stored: float) -> str:
    """Check all modified values, then emit an exact dyadic Lean input."""
    a, b = before.split(), after.split()
    if len(a) != 13 or len(b) != 13 or a[:1] != ["IN"] or b[:1] != ["OUT"] or a[1] != b[1]:
        raise ValueError("Malformed cap trace")
    n = -int(a[1])
    if not 1 <= n <= 3:
        raise ValueError("Expected layered snow")
    raw = [int(s, 16) for s in a[2:]]
    out = [int(s, 16) for s in b[2:]]
    pre, cap, dt, depth, initial, *layers = map(real32, raw)
    post, cap2, dt2, dz, rate, *updated = map(real32, out)
    if cap != cap_mm or cap != cap2 or dt != 3600 or dt != dt2 or initial != 0 or min(depth, dz, layers[2]) <= 0:
        raise ValueError("Invalid cap inputs or outputs")
    if min(*layers, *updated) < 0 or raw[5:7] != out[5:7] or raw[8:] != out[8:]:
        raise ValueError("Invalid layer mutation")
    if stored != post or overflow != real32(int.from_bytes(struct.pack(">f", rate * dt), "big")):
        raise ValueError("Driver differs from cap trace")
    x = [z3.fpBVToFP(z3.BitVecVal(v, 32), F32) for v in raw]
    expected = transition(x[0], x[1], x[8 - n : 8], x[11 - n :], x[3], x[2], x[4])
    for term, idx in zip(expected, (7, 3, 4, 0), strict=True):
        if not z3.is_true(z3.simplify(z3.fpToIEEEBV(term) == out[idx])):
            raise ValueError(f"Fortran differs from Z3 float32 at field {idx}")
    # Integer units per mm are chosen per row. No decimal rounding.
    values = [
        Fraction(v)
        for v in (
            pre,
            cap,
            layers[2],
            sum(map(Fraction, layers)),
            updated[2],
            sum(map(Fraction, updated)),
            post,
            overflow,
            Fraction(1, 1024),
        )
    ]
    scale = max(v.denominator for v in values)
    return " ".join(str(int(v * scale)) for v in values)


def check_lean(lines: list[str], *, expected: str = "PASS") -> None:
    if not lines:
        raise ValueError("Empty trace")
    proc = subprocess.run([str(LEAN)], input="\n".join(lines) + "\n", text=True, capture_output=True, check=True, timeout=60)
    if proc.stdout.splitlines() != [expected] * len(lines):
        raise ValueError("Lean rejected cap trace or returned incomplete results")
