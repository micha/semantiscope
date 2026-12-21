# Quint 0.34.0 interoperability feasibility

## Result

**Demonstrated:** the installed, unmodified Quint 0.34.0 can participate in both roles in a real **compiled native caller → Quint component → compiled native dependency → Quint continuation → native caller** path. The native caller makes one synchronous outer call and blocks until its final `Return`. The generic host retains the model instance; the native dependency retains its own state across calls.

This requires an **explicit model-level yield/resume convention and an external dispatcher**. It does **not** demonstrate automatic foreign-function calls, native stack suspension inside Quint, a complete generic conformance validator, or production readiness. No production files, technology choices, or reference documents were changed.

## Mechanism

1. A compiled C caller emits a typed-protocol `Call` envelope and waits on its input pipe.
2. The unchanged host discovers the selected Quint module's public type metadata. It validates the request and constructs literal Quint IR from the data, then evaluates and commits `start(request)`.
3. The model's `out` variable contains ordinary nested data: either `Call(dependencyRequest)` or `Return(result)`.
4. After committing the action, the host sends an actual `Call` to the persistent C dependency. The dependency updates its real native state and replies. The host does not calculate or predict its answer.
5. The host validates the **actual reply** and evaluates and commits `resume(reply)`. This can yield another dependency call. Only the final `Return` is written to the still-blocked native caller.

`init`, `start`, `resume`, `out`, `Call`, and `Return` are proposed interface conventions, **not Quint runtime primitives**. A single synchronous outer call spans several separate evaluator invocations. Continuation state is explicit Quint variables, not a suspended native/Quint stack. Newline JSON and processes are only this experiment's transport; no direct C ABI embedding was tested.

### Generic infrastructure versus example behavior

`quint-host.cjs` contains schema discovery, a schema-directed literal-IR codec, evaluator state advancement, and the protocol dispatcher. `native-wire.cjs` contains process framing only. Neither contains the examples' field names, arithmetic, expected results, or model-name branches. All model variables are discovered for state inspection; there is no application-specific snapshot mapping.

The same files run both `accumulator.qnt` and `tickets.qnt`, with different input/result schemas and control flow. The C caller is schema-independent transport. The C dependency is an actual implementation of one small accumulator service, legitimately domain-specific provider code. The test script's scenario inputs and expected-result assertions are **experiment evidence, not generic host logic or a conformance-verdict engine**. The two models reuse that one provider; this does not prove arbitrary programs can be validated without further design. In particular, the native dependency was **not checked against a separate Quint dependency contract**: its reply ledger is schema-checked and logged, but the consumer does not validate that ledger against modeled provider state.

## Reproduce

From the repository root, with the [prerequisites](../README.md#replay) installed:

```sh
cd experiments/interop
bash run-all.sh
```

Observed final result:

```text
PASS: build, independent native tests, both model typechecks, public type metadata, mixed-path interoperability
```

The script executes these substantive commands in this directory and preserves their output:

```sh
cc -std=c11 -Wall -Wextra -Werror -O2 native.c -o native
python3 native-selftest.py
quint typecheck accumulator.qnt
quint typecheck tickets.qnt
quint typecheck discovery-types.qnt --out discovery-cli-types.json
node type-discovery.cjs discovery-types.qnt
node type-discovery-selftest.cjs
node test-interop.cjs
node peer-ir-codec-review.cjs
```

`test-interop.log` reports:

```text
PASS: native -> Quint -> persistent native -> Quint -> native, 2 models, native-result sensitivity, persistent state, rejection without rollback, typed negative cases, standalone/effect separation
```

`environment.log` records Quint 0.34.0 and the installed tools. `native-build.log` identifies the produced binary as native ELF, ARM aarch64. `native-selftest.log`, typecheck logs, `interop-evidence.json`, and `evidence-summary.json` preserve results. Empty successful typecheck logs mean exit status zero, not skipped checks.

The executable interfaces are independently usable:

```sh
./native caller '{"tag":"Call","value":{"any":"request"}}'
# Emits the Call, then blocks until a Return JSON line is supplied on stdin.
./native dependency 0
# Persistent service: accepts Call lines; emits actual Return lines.
```

Core mixed-path sources are `native.c`, `native-wire.cjs`, `quint-host.cjs`, the two models, and `test-interop.cjs`. The other sources/probes independently check native behavior and public type discovery. The binary and JSON/log outputs are reproducible generated evidence, not required hand-maintained inputs.

## Evidence

### Actual replies determine outputs and continuation

The accumulator service computes `nativeTotal += sum(request.numbers) + configuredBias` and returns its current ledger. The model adds the returned `value` to its own retained total. Three separate synchronous outer calls use `[3,4]`, `[-2]`, and `[]`:

| Native bias | Actual native reply values | Quint retained totals | Quint call counts |
| --- | --- | --- | --- |
| `0` | `7, 5, 5` | `7, 12, 17` | `1, 2, 3` |
| `10` | `17, 25, 35` | `17, 42, 77` | `1, 2, 3` |

The requests and model are unchanged; only the native service configuration changes. The returned values and model state change accordingly. Captured native logs show the real request, invocation count, and updated ledger for every effect.

The second model accepts a nested `Issue`/`Cancel` variant and returns a nested `Granted`/`Refused` variant. With the same first `Issue(weight=3)` input:

| Native bias | Actual reply sequence | Continuation | Final result |
| --- | --- | --- | --- |
| `0` | `3, 6` | First reply causes a **second actual native call** | `Granted(ticket=6)`, readings `[3,6]` |
| `-10` | `-7` | First reply causes immediate return; **no second native call** | `Refused`, readings `[-7]` |

Thus the continuation is not merely a preselected output fixture. A second call to the first tickets instance retains `attempts=2` and uses the same native ledger; it observes `-94` after cancelling weight `100`.

### State, rejection, and typing

- The accumulator's second outer call explicitly returns `accepted=false` **after** its native effect. At bias zero the dependency retains total `5`, and Quint retains `calls=2,total=12`. The third call observes the retained native total `5` and ends with Quint total `17`. Rejection is not rollback.
- Nested records, lists, integers, booleans, strings, input variants, and output variants cross the real path. Literal IR and LF-only wire framing preserve quotes, backslashes, literal `\\n`, newline/tab/NUL characters, Unicode including U+2028/U+2029 separators, and code-like text as data. Regression assertions cover these cases end to end.
- Wrong nested booleans, unsafe integers, unknown variants, and missing/extra record fields are rejected before dispatching an effect. The model stays unchanged in those pre-start cases.
- A deliberately corrupted reply **after a real native call** is rejected before `resume`: the native total remains `8`, while Quint remains in its committed waiting state (`calls=1,total=0,waiting=true`). No recovery or rollback is claimed.
- Independent native tests establish that the C caller blocks until a return, the C dependency has persistent state, negative arithmetic works, JSON escaped protocol keys work, and eight malformed/ill-typed/unsafe inputs fail before native mutation.

### Standalone evaluation is not composition

A separate test evaluates `start`, reads the resulting `Call` data, and stops. Native invocation count and native logs remain zero, while Quint is waiting for a reply. This shows why merely printing a step result is insufficient. The mixed-path tests additionally execute the compiled dependency, feed its reply back, and deliver the final result to the blocked compiled caller.

**No model checker or speculative simulator invoked native code.** This experiment uses direct committed evaluator actions. Real effects occur only in the external dispatcher after a yield is committed. Exhaustive checking, generated-history replay, nondeterministic conformance, and model-checking coverage were not attempted.

## Type discovery and API limits

The **public CLI** emits structural metadata via `quint typecheck --out`. The **public package root** exposes parsing, `analyzeModules`, declarations, type schemes, and printing. `type-discovery.cjs` and `discovery-types.qnt` independently demonstrate discovery and local alias expansion, including parameterized aliases, tuples, sets, map types, and polymorphism. Type metadata is broader than the exercised runtime codec.[^types]

The **public package root does not export the evaluator**. This experiment imports installed `dist/src/runtime/impl/evaluator`, `dist/src/rng`, and `dist/src/runtime/trace`. These are version-sensitive internal APIs, used without modifying package files. The TypeScript REPL is a documented alternative way to retain/evaluate state, but was not used for the final bridge.[^repl]

The host supports concrete local aliases, safe JSON integers, booleans, strings, finite lists, closed records, and payload variants. It deliberately does not implement tuples/unit, sets, maps, opaque types, open/polymorphic boundary rows, general imported aliases/type applications, or arbitrary-precision integer transport. The broader metadata probe is **not** evidence those values crossed the native boundary.

Metadata does not infer interface roles, durability, dependency identity/version/bindings, scheduling, or rejection semantics. This host uses explicit conventional declaration names and binds every yielded `Call` to one supplied native instance. Multiple services, cycles/callbacks, reentrancy, shared-instance topology, and dynamically discovered bindings were not tested. Retained state here survives calls in one running instance; **disk durability and restart recovery were not tested**.

## Classification and recommendations

| Classification | Claim |
| --- | --- |
| **Demonstrated** | Real mixed synchronous path in both roles, actual native-result-driven continuation, multiple yields, retained model/native state across calls, rejection without implicit rollback, typed nested data, same host across two differently shaped models, public type discovery. |
| **Feasible but unproven** | A broader generic interface compiler, richer value transport, more components and native languages, generated-history replay, supported-API/REPL embedding, efficient in-process ABI, performance, crash recovery, and production use. |
| **Requires design changes** | Formalize explicit `start/resume/out`-style conventions and the value subset; specify dependency bindings and instance identity; decide whether to support internal embedding APIs; define nondeterminism, disabled actions, host failures, retries, divergence, and observation boundaries. These are design recommendations only, not edits to the reference design. |
| **Infeasible under current constraints** | Obtain automatic C FFI/coroutine behavior from ordinary `Call` data using only the inspected public evaluator-free exports, with no dispatcher/protocol convention; losslessly transport all Quint types through this deliberately limited codec; or promise implicit rollback of already committed native effects. No claim is made that a different runtime/design could not add these facilities. |

**Recommendation:** treat this as positive evidence for an explicit synchronous protocol/FSM bridge, not as adoption of a runtime or proof of a generic validator. Before a broader prototype, agree on interface roles, value representation, dependency binding, and failure semantics. Keep effectful dispatch outside model checking, and distinguish retained call-to-call state from durable storage transactions.

## Cross-checks

The pair independently reviewed each other's contributions. The liaison rebuilt/reran the native tests and independently checked public alias/parameter/type expansion. The teammate reviewed the host/models/transport/scenarios and independently reran the mixed path and strict schema tests. Review caught a stdio-drain race, a substantive JSON-versus-Quint string-escape mismatch, and Unicode separators incorrectly treated as wire framing; the implementation now waits for process `close`, uses literal IR data instead of interpolated source, and frames only on ASCII LF. The final versions and string regressions were rechecked. No production-hardening, formal coverage, restart behavior, or performance result is claimed.

[^types]: Further public/internal API details and limits: `TYPE-NOTES.md`; CLI metadata reference: <https://github.com/quint-co/quint/blob/v0.34.0/docs/content/docs/quint.md>.
[^repl]: Version-pinned REPL examples consulted through Context7 `/quint-co/quint`, version `0.34.0`: <https://github.com/quint-co/quint/blob/v0.34.0/quint/integration-tests/runtime/typescript/repl.md>. Installed source/declarations were the authority for the actual embedding calls.
