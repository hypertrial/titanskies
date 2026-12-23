#!/bin/bash
set -eu
d="$PWD/../titanskies-data"
lib="$d/baker-rerun/model/env"
src="$d/japan-20261221/messages/build5/src"
out="$d/station-audit"
mkdir -p "$out"
"$lib/bin/arm64-apple-darwin20.0.0-gfortran" -I"$src/include/bufr_4" -S research/station/reference.f90 -o "$out/ref.s"
clang -c "$out/ref.s" -o "$out/ref.o"
clang "$out/ref.o" "$src/libbufr_4.a" -L"$lib/lib" -Wl,-rpath,"$lib/lib" -lgfortran -o "$out/reference"
