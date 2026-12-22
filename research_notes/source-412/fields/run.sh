set -euo pipefail
export TMPDIR="$PWD/tmp"
test "$(df -kg . | tail -1 | awk '{print $4}')" -gt 60
cc -O3 -fmodules-cache-path="$TMPDIR/modules" fields/scan.c -o fields/scan
tar -xOzf ../observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz | fields/scan > fields/source.psv
cut -d'|' -f1-9 fields/source.psv | cmp - ../radius/periods/all.psv
echo PASS exact re-extraction
