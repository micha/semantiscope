# Native protocol and cost spike

## Result

The generated Quint record types support ordinary nested synchronous native calls and interchangeable providers without a per-application validator adapter. In this small optimized workload, static bindings compile to exactly the same instructions as handwritten flattened code. Runtime-rebindable bindings retain an indirect call and measurable cost. This is **not** a Quint evaluator bridge, behavioral conformance result, or general zero-overhead proof.

## Mechanism

- `runtime.hpp` supplies generic static and runtime-erased bindings plus a runtime-owned `Retained<State>`. Implementations receive their declared state; callers receive only the provider's typed port. A compile-time check rejects a provider returning the wrong generated result type.
- `components.hpp` contains normal Store and Client application implementations using `generated/protocol.hpp`. Client synchronously calls Store, consumes its returned value, increments its retained call count, and may reject the outer request. Rejection does not undo the Store call.
- The same Store and Client state objects survive static binding reconstruction and dynamic implementation rebinding. Dynamic tests use the **same caller binding** before and after rebind. This changes between two implementations already compiled into the executable, not unloaded/reloaded shared libraries.
- Validation builds enable `Retained::observe()` with `SEMANTISCOPE_OBSERVE` and use the shared generic `observation/observe.hpp`. Production does not include or invoke the observer. Generated descriptors have no registration or static initialization.
- The unrelated Sensor implementation also uses this unchanged runtime and observer in `observation/check.cpp`.

Native encapsulation is a convention, not a sandbox: this code does not prevent arbitrary C++ from hiding state or accessing uncontrolled effects. Owners and dynamic implementation objects must outlive their bindings; rebinding is only tested between synchronous outer calls.

## Functional checks

`test.cpp` performs 14 checked assertions, including both static and dynamic paths. Histories end immediately after caller rejection, before any later request could reveal a lost update:

```json
{"store":{"value":22},"client":{"calls":2},"result":{"value":22,"accepted":false}}
```

After replacing the provider and making another call, both paths observe:

```json
{"store":{"value":25},"client":{"calls":3},"result":{"value":25,"accepted":true}}
```

Normal tests and AddressSanitizer/UndefinedBehaviorSanitizer pass. A negative compile fixture returning `Client::Result` from a Store provider is rejected. An independent Python reference agrees with all three benchmark variants for a bounded 12,288-operation history, for both runtime provider selections. Longer timing runs compare every returned-result checksum across variants and check the final value independently; they are not independently interpreted by Quint.

## Benchmark

Command from the workspace root:

```sh
bash scripts/reproduce.sh --samples 9 --target-ms 125
```

The root script regenerates interfaces, runs generation regressions and the three Quint pure unit tests, checks observation, then invokes `python3 native/run.py --samples 9 --target-ms 125`. The native runner forces a rebuild and records raw samples, source/dependency fingerprints, compiler/platform information, checks, symbols, and disassembly under `native/evidence/`. The full run is captured in `results/reproduce.log`.

Recorded environment: GCC 16.2.0, Quint 0.34.0, Linux aarch64 VM. Production uses C++20, `-O3 -DNDEBUG -fno-ipa-icf`, strict warnings, separately compiled `dynamic.cpp`, and **no LTO**. Identical-code folding is disabled so distinct baseline and static symbols remain inspectable.

Each process generates the same 4,096 bounded input records before timing, warms up for 64 rounds, then executes 34,558 rounds: **141,549,568 outer calls per sample**. Each result updates a rolling checksum. Nine samples per variant run in deterministic randomized order, pinned to CPU 0; runtime provider selection alternates. Allocation, input generation, observation, serialization, and Quint execution are not timed. Initialization of bindings inside each run is included once.

| Native path | Median ns/outer call | Min–max ns/call | Median / direct |
| --- | ---: | ---: | ---: |
| Handwritten flattened baseline | 0.8258 | 0.8166–0.8375 | 1.0000 |
| Generated types + static nested bindings | 0.8376 | 0.8172–0.8474 | 1.0143 |
| Generated types + runtime-erased Store binding | 0.9545 | 0.9245–1.3629 | 1.1558 |

All timing runs return final value `315860120` and checksum `10364015409529252982`.

Compiler evidence is stronger than interpreting the tiny static timing difference: `run_direct` and `run_static` contain the exact same **39 AArch64 instruction words (156 bytes)**. `run_dynamic` contains 65 words (260 bytes), including an inner-loop `blr` indirect call. No observer symbols appear in the production binary; absence of symbols alone would not establish absence of inlined observation, so this is combined with source separation and the exact baseline/static instruction comparison.

## Limitations

- The integer-only workload is deliberately small. It does not represent storage, large records, map operations, persistence, application throughput, or effects. No CPU isolation, frequency control, hardware counters, or statistical significance analysis was performed; wall-clock measurements are VM-local evidence.
- The benchmark returns accumulated values and checksums, not `Client::State.calls`. The compiler removes that dead retained counter in both direct and static paths. Functional validation builds separately inspect and check it. Opcode identity therefore does not establish equal cost when all state must remain live or be observed at every transition.
- Runtime dispatch also inhibits optimization across the Store call. The measured difference is **not** a pure indirect-instruction latency measurement, and runtime rebinding is not required by the static production example.
- Production and validation are separate builds/instantiations of the same application source, not evidence that arbitrary builds are behaviorally equivalent. Static substitution reconstructs bindings; runtime substitution retains dispatch. Neither result proves a universally free native component boundary.
- Quint `int` maps to `int64_t` only within an explicit representable subset. Arithmetic must stay in range; the tested input/round bounds ensure this. No general overflow checking or complete Quint/native ABI is implemented.
- The runtime demonstrates synchronous local, acyclic, one-outer-request execution only. Concurrent requests, restarts, persistent/volatile partitioning, transactional rollback, environment mediation, dependency approval/version resolution, and evaluator-driven generic conformance remain unimplemented.

## Evidence and review

- `evidence/results.json`: all raw timings, methodology, environment, short independent reference runs, instruction fingerprints, and source/dependency hashes.
- `evidence/disassembly.txt`, `evidence/symbols.txt`: compiler output.
- `evidence/build-and-checks.txt`, `evidence/bad-provider.txt`: normal/sanitizer results and expected type-error diagnostics.
- Reproduce the recorded operation count with `python3 native/run.py --samples 9 --rounds 34558`; wall-clock results will vary.

The other teammate independently reran the native tests and sanitizers, the six short reference comparisons, and the exact instruction-word comparison. Their review caught an overbroad same-caller rebind test; it was corrected and the substantive fix rerun. Reciprocal review independently regenerated the interfaces and reran generic observation, Sensor, generation-negative tests, and observer sanitizers; cross-sum generated-name collisions, reserved module names, and empty-record edge cases were corrected and the expanded regression suite independently rechecked.
