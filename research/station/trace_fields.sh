#!/bin/bash
# Stream both complete archives. Retain every Source 412 measurement and its original key.
set -euo pipefail
: "${X:?Set X to a private absolute scratch directory}"
test -d "$X"
cd "$(dirname "$0")/../.."
d=../titanskies-data
cc -Wall -O3 -DALL_MEASUREMENTS research/source412/census.c -o "$X/measurements"
for day in 18 21; do
  archive="$d/verified/ghcnh-20261221.tar.gz"
  if [[ $day == 18 ]]; then
    archive="$d/observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz"
  fi
  if [[ -f "$X/$day.sha256" ]]; then
    (cd "$X" && shasum -a 256 -c "$day.sha256")
    cmp "$X/$day.log" "$d/source412-v2/$day.log"
    continue
  fi
  test "$(df -Pk "$X" | tail -1 | awk '{print $4}')" -gt 33554432
  stage=$(mktemp -d "$X/scan-$day.XXXXXX")
  (cd "$stage"
   tar -xOzf "$OLDPWD/$archive" | "$X/measurements" 2>"$day.log" > measurements.psv
   duckdb -bail -c "
   set threads=3; set preserve_insertion_order=false; set memory_limit='2GB';
   copy (select file_no::int file_no,row_no::int row_no,* exclude(file_no,row_no)
   from read_csv('measurements.psv',header=true,delim='|',quote='',all_varchar=true,parallel=true))
   to '$day.parquet' (format parquet,compression zstd);"
   shasum -a 256 "$day.parquet" "$day.log" > "$day.sha256")
  cmp "$stage/$day.log" "$d/source412-v2/$day.log"
  mv "$stage/$day.parquet" "$stage/$day.log" "$X/"
  mv "$stage/$day.sha256" "$X/"
  rm "$stage/measurements.psv"
  rmdir "$stage"
done
