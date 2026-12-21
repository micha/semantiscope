#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
{
  printf 'workspace='; pwd
  printf 'quint='; command -v quint
  quint --version
  printf 'node='; node --version
  printf 'compiler='; cc --version | head -n 1
  uname -s -m
} > environment.log
cc -std=c11 -Wall -Wextra -Werror -O2 native.c -o native > native-build.log 2>&1
file native >> native-build.log
python3 native-selftest.py > native-selftest.log 2>&1
quint typecheck accumulator.qnt > accumulator-typecheck.log 2>&1
quint typecheck tickets.qnt > tickets-typecheck.log 2>&1
quint typecheck discovery-types.qnt --out discovery-cli-types.json > discovery-cli.stdout.log 2> discovery-cli.stderr.log
node type-discovery.cjs discovery-types.qnt > discovery-public-types.json 2> discovery-public.stderr.log
node type-discovery-selftest.cjs > type-discovery-selftest.log 2>&1
node test-interop.cjs > test-interop.log 2>&1
node peer-ir-codec-review.cjs > peer-ir-codec-review.log 2>&1
node - <<'NODE' > evidence-summary.json
const { evidence } = require('./interop-evidence.json');
console.log(JSON.stringify(evidence.filter(x => x.returns || x.returned || x.state || x.labels).map(x => ({
  test: x.test, returns: x.returns, returned: x.returned,
  firstCallInvocations: x.firstCallInvocations, totalInvocations: x.totalInvocations, nativeInvocations: x.nativeInvocations,
  labels: x.labels, state: x.state,
})), null, 2));
NODE
printf 'PASS: build, independent native tests, both model typechecks, public type metadata, mixed-path interoperability\n'
