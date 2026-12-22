set -eu
export TMPDIR="$PWD/tmp"
python3 -B decode/generate.py > decode/tree.inc
cc -std=c11 -O3 -Wall -fmodules-cache-path="$TMPDIR/modules" decode/fast.c -o decode/fast
