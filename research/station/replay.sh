#!/bin/bash
# From the repository root, after research/source412/replay.sh. Local sibling archives only.
set -euo pipefail
A="$PWD/../titanskies-data/station-audit"
code="$PWD/research/station"
py=.venv/bin/python
mkdir -p "$A"
make lean-test
bash "$code/build.sh"
bash "$code/history.sh"
"$py" "$code/prefixes.py"
"$py" "$code/direct.py"
"$py" "$code/redecode.py" > "$A/redecode.log"
"$py" "$code/census.py"
"$py" "$code/certify.py" > "$A/certs.log"
(cd "$A" && duckdb -csv -bail < "$code/reference.sql" > verified.log)
tar -xOzf ../titanskies-data/radius/raw/20260401.tar.gz gdas.adpsfc.t18z.20260401.bufr > "$A/april.bufr"
"$py" "$code/fixture.py" > "$A/fixture.log"
"$py" "$code/subsets.py"
"$py" "$code/packets.py" > "$A/packet.log"
"$py" "$code/kernel.py" > "$A/kernel.log"
(cd "$A" && duckdb -csv -bail < "$code/order.sql")
"$py" "$code/order.py" > "$A/order.log"
# The national API has a rolling archive. Preserve each response.
"$py" "$code/agency.py" > "$A/agency.log"
(cd "$A" && duckdb -csv -bail < "$code/latvia.sql")
"$py" "$code/corroborate.py" > "$A/replication.log"
"$py" "$code/summary.py"
