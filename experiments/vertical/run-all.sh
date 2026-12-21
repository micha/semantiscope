#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
ROOT="$PWD"
OUT=${1:-$ROOT/evidence/main}
case "$OUT" in "$ROOT"/*) ;; *) echo 'Output must stay inside vertical' >&2; exit 2;; esac
mkdir -p "$ROOT/generated" "$OUT"
quint --version > "$OUT/quint-version.txt"
quint typecheck "$ROOT/contracts.qnt" --out "$ROOT/generated/quint-ir.json" > "$OUT/typecheck.log" 2>&1
python3 "$ROOT/generate.py" "$ROOT/generated/quint-ir.json" "$ROOT/generated/contracts.hpp" --metadata "$ROOT/generated/metadata.json"
python3 "$ROOT/test-generation.py" > "$OUT/generator-selftest.log" 2>&1
c++ -std=c++20 -O2 -Wall -Wextra -Werror "$ROOT/native.cpp" -o "$ROOT/native" > "$OUT/native-build.log" 2>&1
c++ -std=c++20 -O2 -Wall -Wextra -Werror "$ROOT/mutants.cpp" -o "$ROOT/mutants" > "$OUT/mutants-build.log" 2>&1
c++ -std=c++20 -O2 -Wall -Wextra -Werror "$ROOT/test-codec.cpp" -o "$ROOT/test-codec" > "$OUT/codec-build.log" 2>&1
"$ROOT/test-codec" > "$OUT/codec-selftest.log" 2>&1
node "$ROOT/test-evaluator.cjs" > "$OUT/evaluator-selftest.log" 2>&1
node "$ROOT/test-failclosed.cjs" "$OUT" > "$OUT/failclosed.log" 2>&1
node "$ROOT/run-experiment.cjs" "$OUT" > "$OUT/experiment.log" 2>&1
printf 'PASS: native build, real Quint type generation/evaluator, all four bindings and controls\n'
