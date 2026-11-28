#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 3 ]]; then
  printf '%s\n' 'Usage: build_lane.sh FROZEN_CHECKOUT EMPTY_OUTPUT CPYTHON_3_12_11' >&2
  exit 2
fi
lane=$(cd -- "$(dirname -- "$0")" && pwd -P)
predecessor=$1
out=$2
python=$3
export PYTHONDONTWRITEBYTECODE=1
"$python" -I -B -c 'import platform; raise SystemExit(platform.python_implementation() != "CPython" or platform.python_version() != "3.12.11")'
mkdir -m 700 "$out"
node "$lane/build_source.mjs" "$predecessor" "$out/source-proof" --build > "$out/source-proof.json"
"$python" "$lane/build_successor.py" --predecessor "$predecessor/bundle" --proof "$out/source-proof" --output "$out/bundle" > "$out/build.json"
"$python" "$lane/journeys.py" "$out/bundle" "$out/journeys"
