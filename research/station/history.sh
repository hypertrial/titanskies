#!/bin/bash
set -euo pipefail
out=../titanskies-data/station-audit
old=../titanskies-data/rainfall-verification-v1
cc -O3 research/source412/census.c -o "$out/scan"
for f in "$old"/vintage/*.tar.gz; do
  name=$(basename "$f" .tar.gz)
  tar -xOzf "$f" | "$out/scan" > "$out/$name.psv" 2> "$out/$name.log"
done
cat "$old"/history/GHCNh_*.psv | "$out/scan" > "$out/earlier.psv" 2> "$out/earlier.log"
