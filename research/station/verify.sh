#!/bin/bash
set -euo pipefail
A=../titanskies-data/station-audit
bin=lean/.lake/build/bin
.venv/bin/python research/station/summary.py
while read -r month n passed digest; do
  echo "$month $n $passed"
done < "$A/certs.log" | xargs -P 3 -n 3 bash -ec '
  result=$(lean/.lake/build/bin/station_audit < "../titanskies-data/station-audit/$1.cert")
  test "$result" = "$2 $3"
  echo "$1 $result"
' _
test "$("$bin/station_order" < "$A/order18.txt")" = 54690
test "$("$bin/station_order" < "$A/order21.txt")" = 55257
test "$("$bin/station_audit" packets "$A/packet.bin" < "$A/packet.csv")" = 162578
(cd lean && lake env lean "../$A/Witness.lean")
