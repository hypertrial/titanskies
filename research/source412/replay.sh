#!/usr/bin/env bash
# Run from the repository root with the archived sibling data tree.
set -euo pipefail
code="$PWD/research/source412"
data="$PWD/../titanskies-data"
out="$data/source412-v2"
py="$PWD/.venv/bin/python"
mkdir -p "$out"
make lean-test
shasum -a 256 -c "$code/inputs.sha256"
(cd "$data/rainfall-verification-v1" && duckdb -bail -csv < "$code/../../research_notes/source-412/fields/reconcile.sql")
cc -O3 -Wall -Wextra "$code/census.c" -o "$out/census"
for day in 18 21; do
  archive="$data/verified/ghcnh-20261221.tar.gz"
  if [[ $day == 18 ]]; then
    archive="$data/observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz"
  fi
  tar -xOzf "$archive" | "$out/census" > "$out/$day.tmp" 2> "$out/$day.log"
  mv "$out/$day.tmp" "$out/$day.psv"
done
"$py" "$code/index.py" 18 21
"$py" "$code/probe.py" seal
"$py" "$code/replicate.py" seal
"$py" "$code/decode.py"
"$py" "$code/probe.py" compare
"$py" "$code/witness.py"
"$py" "$code/index.py" weather
"$py" "$code/compare.py" rain other
"$py" "$code/replicate.py" compare
cd "$out"
for stage in rain weather positions transfer sensitivity revisions triples; do
  duckdb -csv -bail < "$code/$stage.sql"
done
test "$("$code/../../lean/.lake/build/bin/titanskies_triples" < triples-check.txt)" = 708786
shasum -a 256 ./*.csv ./*.log ./*.ok ./*.parquet ./*.txt ./*.json ./*.sha256 weather/*.sha256 > manifest.tmp
mv manifest.tmp MANIFEST
