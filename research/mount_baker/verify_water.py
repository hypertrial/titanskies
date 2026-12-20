"""Prove the snow cap obligations and optionally check the archived Fortran runs."""

import argparse
import hashlib
import struct
import tempfile
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from .water_cases import CAPS, FRACTIONS, archived_outputs, cases
from .water_evidence import verify_evidence
from .water_fortran import build, execute
from .water_proof import check_lean, check_trace, prove, prove_binary32, real32

# Hash of case identities, areas and binary32 driver inputs, in study order.
INPUT_HASH = "1b368c91aa0235c2b766b2e60e6956161449c047909cb2946f068612055499ae"
# Big-endian binary32 quadruples from newyear_storage.csv and extended.csv
# reordered to the same event, cap, fraction, cell and hour as cases().
OUTPUT_HASH = "8f1c3c843cc8a6714c4d81fb1aad5b8703ffc7b9dc67bae16f2ce87bb18476b2"
# Rounded cubic metres, half and full snowfall, in increasing cap order.
VOLUMES = {
    "jan24": ((166271, 150232, 134193, 56513, 3050), (332539, 316500, 300462, 178383, 113023)),
    "jan25": ((51947, 34465, 22662, 0, 0), (103891, 84966, 68927, 13246, 0)),
    "mar25": ((5850, 0, 0, 0, 0), (11701, 2160, 0, 0, 0)),
    "dec25": ((18957, 601, 0, 0, 0), (37916, 16531, 1202, 0, 0)),
}


def volume_line(pairs, target):
    """Retain the exact binary32 depths and binary64 cell areas for Lean."""
    values = [Fraction(x) for pair in pairs for x in pair]
    scale = max(x.denominator for x in values)
    return f"V {scale} {target} " + " ".join(str(int(x * scale)) for x in values)


def f32(text):
    return struct.unpack(">f", struct.pack(">f", float(text)))[0]


def run_cases(root, stock, trace):
    archived = archived_outputs(root)
    batch = []
    inputs = hashlib.sha256()
    metadata = []
    for event, cap, fraction, cell, area, commands in cases(root):
        inputs.update(event.encode() + struct.pack(">idid", cap, fraction, cell, area))
        for token in commands.split():
            inputs.update(struct.pack(">f", float(token)))
        batch.append(commands.replace("1\n", f"1\n{cap}\n", 1))
        lines = commands.splitlines()
        for hour, line in enumerate(lines[3::2]):
            snow, rain, _, _, dt = map(f32, line.split())
            if rain != 0 or dt != 3600:
                raise ValueError("Unexpected forcing in dry-snow study")
            initial = f32(lines[1].split()[0]) if hour == 0 else None
            metadata.append((event, cap, fraction, cell, hour + 1, area, initial, snow))
    if inputs.hexdigest() != INPUT_HASH or len(metadata) != 1560:
        raise ValueError("Study inputs or event coverage changed")
    command = "".join(batch)
    raw = execute(stock, command)
    traced = execute(trace, command)
    if len(traced) != 3 * len(metadata) or traced[2::3] != raw:
        raise ValueError("Instrumented and stock runs differ or are incomplete")
    outputs = hashlib.sha256()
    lean = []
    volumes = defaultdict(list)
    final_storage = defaultdict(dict)
    peak_residual = peak_exact = overshoot = 0
    previous = 0
    for j, (event, cap, fraction, cell, hour, area, initial, snow) in enumerate(metadata):
        before, after, output = traced[3 * j : 3 * j + 3]
        stored, overflow, bottom, residual = map(f32, output.split())
        key = event, cap, fraction, cell, hour
        packed = struct.pack(">ffff", stored, overflow, bottom, residual)
        if archived.pop(key, None) != (area, packed):
            raise ValueError(f"Missing or mismatched storage row: {key}")
        outputs.update(packed)
        if initial is not None:
            previous = initial
        # The driver is compiled with ponding guards and no sublimation/frost.
        # Re-evaluate the budget over the returned binary values without doing
        # the subtraction in single precision at ~5000 mm.
        error = Fraction(previous) + 3600 * Fraction(snow) - Fraction(stored) - Fraction(overflow) - Fraction(bottom)
        if bottom != 0 or abs(residual) >= 0.0005 or abs(error) > Fraction(1, 1024) or (fraction == 0 and overflow != 0):
            raise ValueError(f"{event} step {j}: water accounting outside study bounds")
        budget = [Fraction(previous), 3600 * Fraction(snow), Fraction(stored), Fraction(overflow), Fraction(1, 1024)]
        scale = max(v.denominator for v in budget)
        lean.append("B " + " ".join(str(int(v * scale)) for v in budget))
        previous = stored
        peak_exact = max(peak_exact, abs(error))
        peak_residual = max(peak_residual, abs(residual))
        overshoot = max(overshoot, stored - cap)
        fields = before.split()
        if not (4900 <= real32(int(fields[2], 16)) <= 5500 and 3000 <= real32(int(fields[9], 16)) <= 5500):
            raise ValueError("Trace outside bounded Z3 domain")
        lean.append(check_trace(before, after, cap, overflow, stored))
        volumes[event, cap, fraction].append((overflow, area))
        if fraction == 1:
            final_storage[event, cap][cell] = (stored, area)
    if archived:
        raise ValueError("Unexpected additional storage rows")
    if outputs.hexdigest() != OUTPUT_HASH:
        raise ValueError("Compiled Fortran results differ from the archived study")
    for event, (half, full) in VOLUMES.items():
        for fraction, targets in zip(FRACTIONS, ([0] * len(CAPS), half, full), strict=True):
            for cap, target in zip(CAPS, targets, strict=True):
                lean.append(volume_line(volumes[event, cap, fraction], target))
    # Check what remained in the pack independently of the flow records.
    for event, expected in {"jan24": 219516, "jan25": 103891, "mar25": 11701, "dec25": 37916}.items():
        low, high = final_storage[event, 5000], final_storage[event, 5100]
        if low.keys() != high.keys() or any(low[i][1] != high[i][1] for i in low):
            raise ValueError("Unpaired final states")
        lean.append(volume_line([(high[i][0] - low[i][0], low[i][1]) for i in low], expected))
    check_lean(lean)
    print(f"{len(batch)} cases, {len(metadata)} Z3/Lean traces, {len(volumes)} Lean overflow and 4 stored-volume checks passed")
    print(f"Peak mm: driver residual {peak_residual}, exact budget residual {float(peak_exact)}, cap overshoot {overshoot}")
    print("Full snowfall overflow (m³), 5000 and 5100 mm caps:", {e: (v[1][0], v[1][-1]) for e, v in VOLUMES.items()})


def verify_fortran(root, source):
    with tempfile.TemporaryDirectory(prefix="baker-water-") as directory:
        stock, trace = build(source, Path(directory))
        # One mm of rain after a dry snow step. SNOWH2O updates the layers
        # but the branch still reads the earlier total.
        storm = "1\n5000\n5000 10 0 0 0 270\n2\n0.001 0 270 100 3600\n2\n0 0.00027777778 270 100 3600\n"
        rows = execute(trace, storm)
        if rows[2::3] != execute(stock, storm) or len(rows) != 6:
            raise ValueError("Rain control trace mismatch")
        dry = list(map(f32, rows[2].split()))
        check_lean([check_trace(rows[0], rows[1], 5000, dry[1], dry[0])])
        wet = list(map(f32, rows[-1].split()))
        if wet != [5001, 0, 0, 0] or real32(int(rows[3].split()[2], 16)) != 5000:
            raise ValueError("Failed to reproduce rain counterexample")
        # A wet trace must fail the near-equal incoming layer assumption in Lean.
        line = check_trace(rows[3], rows[4], 5000, wet[1], wet[0])
        check_lean([line], expected="FAIL")
        print("Rain counterexample reproduced: 5001 mm stored at 5000 mm limit, no overflow")
        if root is not None:
            run_cases(root, stock, trace)
            verify_evidence(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Pinned NCAR module_sf_noahmplsm.F, required for compiled checks")
    parser.add_argument("--study", type=Path, help="External study root containing baker-full, baker-rerun and snow-audit")
    args = parser.parse_args()
    if args.study and not args.source:
        parser.error("--study requires --source")
    prove()
    prove_binary32()
    check_lean(["5004 5000 4900 5004 4896 5000 5000 4 0", "V 1 4 4 1000"])
    print("Z3 real and bounded IEEE binary32 obligations passed, Lean checker controls passed")
    if args.source:
        verify_fortran(args.study, args.source)
    else:
        print("No Fortran build or archived replay requested")


if __name__ == "__main__":
    main()
