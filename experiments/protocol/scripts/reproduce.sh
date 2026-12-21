#!/usr/bin/env bash
# Local disposable spike only. All outputs remain under this workspace.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p generated results observation/build
{
  echo "workspace=$ROOT"
  echo "quint=$(quint --version)"
  if [[ "$(quint --version)" != "0.34.0" ]]; then
    echo 'This typed-IR experiment is pinned to Quint 0.34.0; inspect schema before changing it.' >&2
    exit 1
  fi
  quint typecheck spec/contracts.qnt --out generated/quint-ir.json
  python3 scripts/generate.py generated/quint-ir.json generated/protocol.hpp
  python3 scripts/check_generation.py
  for component in Store Client Sensor; do
    quint test spec/contracts.qnt --main "$component" --backend typescript --seed 1
  done
  CXX="${CXX:-c++}"
  "$CXX" -std=c++20 -O2 -Wall -Wextra -Werror -pedantic \
    observation/check.cpp -o observation/build/check
  observation/build/check
  "$CXX" -std=c++20 -O1 -g -Wall -Wextra -Werror -pedantic \
    -fsanitize=address,undefined -fno-omit-frame-pointer \
    observation/check.cpp -o observation/build/check-sanitized
  observation/build/check-sanitized
  # Includes native checks, sanitizers, negative compilation, native/Python
  # cross-check, randomized pinned samples, assembly evidence, and source hashes.
  python3 native/run.py "$@"
} 2>&1 | tee results/reproduce.log
