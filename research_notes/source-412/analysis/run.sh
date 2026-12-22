set -euo pipefail
export TMPDIR="$PWD/tmp"
bash analysis/pilot.sh > analysis/pilot.log
duckdb -bail -list < analysis/checks.sql >> analysis/pilot.log
sed 's/@WHERE@/true/' analysis/days.sql > analysis/full.sql
cat analysis/full.sql analysis/exports.sql | duckdb -bail -list analysis/data.db > analysis/log
