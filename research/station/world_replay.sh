#!/bin/bash
# Run from TitanSkies after station/replay.sh, with the same sibling data tree.
set -euo pipefail
out=../titanskies-data/world-order
code=research/station
mkdir -p "$out"
make lean-test
for stage in raw groups targets; do
  .venv/bin/python "$code/world_$stage.py" > "$out/$stage.log"
done
.venv/bin/python "$code/world.py" > "$out/world.log"
.venv/bin/python "$code/world_summary.py"
.venv/bin/python "$code/world_witness.py"
.venv/bin/python "$code/world_kernel.py" > "$out/kernel.log"
.venv/bin/python "$code/world_bundle.py"
