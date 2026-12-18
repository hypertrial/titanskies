#!/bin/sh
set -eu
# Downloads a pinned official release to a caller-selected location outside Git.
root=${TITANSKIES_LEAN_ROOT:-"${RUNNER_TEMP:-/tmp}/titanskies-lean-4.35.0"}
case "$(uname -s)-$(uname -m)" in
 Darwin-arm64) arch=darwin_aarch64; digest=c0c6f34f35ba1dcc5c4a5fd106fefab9eb5e8469712624dd2c868d51b63177c2 ;;
 Linux-x86_64) arch=linux; digest=7289597a44543246c9227b8cae501767e095ce17f6d448b95fc4a8dc97268f6d ;;
 Linux-aarch64) arch=linux_aarch64; digest=c8f0f8a3920e839718b1343e6781fd80a3e9b1024fbcd7078eb30f54e806b028 ;;
 *) echo 'Unsupported Lean platform' >&2; exit 1 ;;
esac
if [ -x "$root/bin/lean" ]; then
  "$root/bin/lean" --version | grep -q 'version 4.35.0' || exit 1
  exit 0
fi
mkdir -p "$root"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cache=${LEAN_ARCHIVE_DIR:-$tmp}
mkdir -p "$cache"
archive="$cache/lean-4.35.0-$arch.tar.zst"
valid() {
  [ -f "$1" ] && printf '%s  %s\n' "$digest" "$1" | shasum -a 256 -c -
}
if ! valid "$archive"; then
  curl --fail --location --retry 2 -o "$tmp/download" "https://github.com/leanprover/lean4/releases/download/v4.35.0/lean-4.35.0-$arch.tar.zst"
  valid "$tmp/download"
  mv "$tmp/download" "$archive"
fi
if command -v zstd >/dev/null 2>&1; then
  zstd -dc "$archive" | tar -xf - --strip-components=1 -C "$root"
else
  tar -xf "$archive" --strip-components=1 -C "$root"
fi
"$root/bin/lean" --version | grep -q 'version 4.35.0'
