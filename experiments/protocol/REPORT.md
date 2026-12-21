# Protocol and native-cost feasibility spike

## Outcome

**Narrow result: a real Quint-derived data interface can support ordinary native calls and generic state observation without mandatory serialization or per-component observation adapters.** A tiny statically bound nested-call example compiles to the same instructions as a flattened baseline. Opaque runtime provider substitution retains dispatch overhead. This is a disposable feasibility experiment, not a technology selection or production implementation.

**This is not an end-to-end conformance demonstration.** Quint 0.34.0 really parses/typechecks the declarations and executes three pure model tests. The native providers are handwritten example implementations, not a Quint evaluator. Both substituted providers are native. No native request/reply is submitted to Quint, no observed state is checked by Quint, and no model continuation is executed here. The evaluator bridge belongs to a separate investigation; this report makes no claim about it.

## Mechanism

1. `spec/contracts.qnt` declares `State`, `Input`, and `Result` types for Store, Client, and an unrelated Sensor. These canonical names are the spike's common role convention, not a mapping file.
2. `quint typecheck --out` emits real declaration/type ASTs and inferred metadata. `scripts/generate.py` reads that successful typed output, not source-text patterns. It generates C++20 types, a type-only schema fingerprint, optional `Contract` aliases, and constexpr field descriptors. It does **not** compile Quint behavior or derive operation semantics from the inferred expression-type table.
3. Generic `Retained<State>` owns state independently of provider implementation objects. Generic static and runtime bindings call providers through the same generated input/result types. A Client synchronously calls the bound Store, uses its returned value, and may then reject its own request.
4. `observation/observe.hpp` walks the actual generated state through generated descriptors. The same code supports records, strings, lists, tuples, and tagged variants. A borrowed leaf sink need not serialize or materialize a snapshot; an optional generic JSON sink does so for fixture output. Production benchmark code does not include or call the observer.
5. A Sensor implementation uses the same binder and observer without changing either. Its nested record, string, boolean, and list exercise a shape unrelated to the scalar Store. These are infrastructure-reuse tests, not conformance verdicts.

Representative source and generated declarations:

```quint
module Store {
  type State = { value: int }
  type Input = { delta: int }
  type Result = { value: int }
  // Pure behavior and a model test are also present in the actual file.
}
module Protocol {
  import Store
  type Step = Call(Store::Input) | Return(Store::Result)
}
```

```cpp
namespace semantiscope::generated::Store {
  struct State { std::int64_t value; /* generated equality */ };
  struct Input { std::int64_t delta; /* generated equality */ };
  struct Result { std::int64_t value; /* generated equality */ };
}
// Protocol::Step is std::variant<Step_Call, Step_Return>, carrying
// Store::Input and Store::Result respectively, without heap boxing.
```

The generated `Call`/`Return` type and observation are demonstrated; yielding, resumption, continuation representation, and dependency routing from a live evaluator are **not**. Production uses normal synchronous calls rather than a universal `Call`/`Return` interpreter.

### Binding and identity

`native/runtime.hpp` contains no application names. It requires a provider callable returning the exact generated result type; a wrong-result provider fails a negative compilation test. The native composition source explicitly supplies the provider instance and retained-state owner.

This proves typed native wiring and preservation of one retained instance across substitution. It does **not** derive required dependencies, approved versions, deployment identity, permissions, or the instance graph from Quint. The type fingerprint identifies types only, not behavior or approval. C++ encapsulation is a convention here, not an enforcement mechanism preventing undeclared provider globals or hidden authoritative state.

## Executed evidence

### Same caller before and after substitution

`native/test.cpp` constructs the runtime-bound Client once and uses that exact object before and after `store.rebind(second)`. The caller source and both retained-state owners are unchanged:

| Boundary | Store value | Client calls | Result |
| --- | ---: | ---: | --- |
| Initial state | 10 | 0 | — |
| Add 7 | 17 | 1 | `{value:17, accepted:true}` |
| Add 5, then caller rejects | 22 | 2 | `{value:22, accepted:false}` |
| Substitute provider; add 3 through the same caller | 25 | 3 | `{value:25, accepted:true}` |

The history is inspected immediately after rejection, before substitution. Thus rejection demonstrably does not imply rollback in this implementation. A separate static replacement test reconstructs bindings over the same retained states; it is explicitly **not** the same caller object or runtime dispatch mechanism. Both providers are already compiled into the executable; library unloading or binary hot-swapping is not tested. Neither test replaces a native provider with a model provider.

### Generic observation and allocation scope

`observation/check.cpp` uses one observer for Store, Client, Sensor, and both protocol variants. It detects a changed nested list element, emits tagged values, and checks string escaping. Sensor additionally runs through the same native retained-state/binding infrastructure.

The allocation probe reports **9 leaves, zero counted allocations**, and verifies that the Store leaf address is the actual fixture field's address, not a projected/copied value. That allocation/address probe uses a standalone typed Store fixture; native functional tests separately inspect the runtime-owned retained state. Counting is enabled only around generic leaf traversal with trivial sinks, after all fixture values have been constructed. It intercepts ordinary replaceable `operator new`/`operator new[]`; it does not intercept direct `malloc`, aligned allocation, external allocators, or kernel allocation. State construction/copying, container growth, JSON snapshots, streams, process startup, sanitizer internals, and native dispatch are outside that count. Packed `vector<bool>` may materialize a scalar proxy value rather than borrow a `bool` reference. No claim of globally allocation-free production or validation follows.

The scalar native calling path has no serialization, snapshot, heap-boxing, or history operation in its source. The compiled static loop contains none either. Strings/lists can allocate for their chosen native storage representation; that is different from compulsory protocol allocation.

### Native cost

The reference machine is AArch64, GCC 16.2.0, with C++20, `-O3 -DNDEBUG -fno-ipa-icf`, separate translation units, and no LTO. `native/evidence/results.json` records flags, environment, source hashes, every sample, and correctness checks. `native/RESULTS.md` gives the detailed native method and recorded timing summary.

Three paths use identical generated scalar value types, runtime-created input arrays, and rolling result checksums:

- **Direct:** handwritten flattened arithmetic, no binding runtime.
- **Static:** Client → statically bound Store through the generic production interface.
- **Dynamic:** the same nesting with a provider selected in a separate translation unit and invoked through an opaque binding.

Direct and static compile to **39 identical AArch64 instruction words** each (156 bytes); dynamic has 65 words (260 bytes) and an inner-loop `blr` indirect call. This is stronger evidence for this example than a timing difference within noise. It is not a guarantee for other compilers, abstraction choices, or applications.

The controlled run uses nine randomized-order, CPU-pinned samples per path, calibrated to about 125 ms per direct sample, with warmup outside timing. All paths and both providers match an independent Python reference for a short history; long-run final values and checksums agree. Timing is VM wall-clock evidence, not an isolated hardware measurement.

| Path | Recorded median ns/outer call | Median / direct |
| --- | ---: | ---: |
| Direct | 0.8258 | 1.0000 |
| Static nested | 0.8376 | 1.0143 |
| Runtime-bound nested | 0.9545 | 1.1558 |

Each recorded sample executes 141,549,568 outer calls. The runtime-bound maximum is 1.3629 ns/call, retained rather than discarded. Raw samples are in `native/evidence/results.json`; reruns may differ, and the identical static/direct instructions make their small timing difference noise rather than demonstrated static overhead.

Retained costs include the application's own arithmetic and checksum, native representations and ownership, and—when requested—runtime dispatch. Dynamic binding retains state/implementation/function pointers and a thunk; static binding can disappear under inlining. The benchmark's final `Client.calls` value is not observed, so the compiler may remove that bookkeeping. We did not measure full live-state observation, map/storage workloads, persistence, arbitrary-precision arithmetic, evaluator execution, decoder/encoder costs, schedulers, transactions, concurrency, failures, or long call chains. The benchmark input array and process I/O allocate outside timing. Do not apply this toy's runtime-dispatch ratio as a general application overhead estimate.

## Representation and scope limits

- **Integers:** Quint `int` is unbounded; this ABI uses unchecked signed 64-bit values. It is only faithful on the exercised bounded histories. Overflow is not checked or modeled and would be C++ undefined behavior. Benchmark deltas are in `[-512,511]`, with at most 4.096 billion calls, keeping all signed intermediates within range. This is not complete preservation of the declared Quint domain.
- **Type subset:** primitive booleans/integers/strings, closed records, finite lists, tuples, and nonrecursive sums are supported by this experiment. Sets, maps/functions, polymorphism, recursive types, open rows, anonymous nested record payloads, and some names are rejected. Several supported shapes have only fixture coverage, not exhaustive representation testing. The typed-IR format is pinned to Quint 0.34.0, not a promised stable external ABI.
- **Selection:** the generator currently traverses all typedefs in all supplied modules. An unsupported verification-only typedef can therefore block generation even if it never crosses a component boundary. Role-reachable export selection remains implementation work.
- **Roles:** configuration and persistent versus volatile state are not separated; a single `State` is used. Crash/restart survival, durable handles, container layout freedom, and optimized storage representations are not demonstrated.
- **Bindings:** dependency declarations, approved versions, shared-instance graphs across multiple consumers, permissions, and bindings agreed between specification and implementation remain unspecified. The native composition is explicit example application wiring, not automatically derived deployment metadata.
- **Behavior:** native fixture assertions and the Python benchmark oracle are handwritten checks of this demo. They are not the Quint-derived replay verdict required by the charter. There is no generic history generator, nondeterministic outcome following, model checking, native/model substitution, or proof that arbitrary implementations expose all authoritative state.

Negative tests cover unsupported sets, parse-only/error output, missing type metadata, generated-name collisions across sums, reserved module names, empty-record reflection compilation, and a provider returning the wrong generated result type. These make the small generator falsifiable; they do not make it production-ready.

## Assumptions challenged

- **“The protocol is used throughout production.”** A common *typed operation interface* can remain throughout this example and disappear under static optimization. A mandatory universal evaluator step/frame/serialization protocol is neither needed by this demo nor established as cost-free. Static wiring and opaque runtime substitution have different costs.
- **“All calls are synchronous.”** Ordinary local, returning, acyclic nesting works. Waiting for environmental events, callbacks, reentrancy, scheduling, cancellation, and concurrency require additional rules; this result does not justify imposing synchronous semantics everywhere.
- **“The model yields Call, resumes on reply, or returns.”** Its typed data shape can be generated from real Quint. Automatic continuation extraction and a working evaluator bridge are separate, unproven claims here.
- **“Transactions are not core; rejection is not rollback.”** The tested outer rejection retains both provider changes and caller bookkeeping. That is a realizable convention, not automatic atomicity. A contract needing undo/publication must specify an operation or service providing it; transaction engines were not tested.
- **“No per-component test glue.”** Type generation, binding runtime, and observation are reused without adapters across unrelated native shapes. The full acceptance criterion still needs the same actual Quint-driven validator to check unrelated component implementations without handwritten test/oracle logic.

## Claim classification

| Classification | Claim |
| --- | --- |
| **Demonstrated** | Real Quint declarations automatically produce native types and generic descriptors; no per-component type maps or observation adapters. |
| **Demonstrated** | The same generated types serve normal native production calls and optional generic observation, including an unrelated Sensor component. |
| **Demonstrated** | Nested synchronous native calls, same-caller runtime provider replacement with retained state, and rejection without rollback. |
| **Demonstrated** | No mandatory serialization or scalar protocol heap allocation; nonallocating borrowed traversal in the measured scope. Static compiler identity and retained dynamic dispatch in this tiny workload. |
| **Feasible but unproven** | Connecting these generated types to an actual Quint evaluator and using unmodified generic infrastructure for behavioral conformance and real model/native substitution. |
| **Feasible but unproven** | Efficient live observation and representation freedom for realistic storage, richer values, more components, languages, and optimized production builds. |
| **Requires design changes** | Specify the supported numeric/value domain, canonical role/export conventions, persistent/volatile ownership, binding/version/identity metadata, and observation safe points. Add semantics for callbacks, environmental waits, and concurrent/failing calls if supported. |
| **Infeasible under current constraints** | Treating this unchecked finite `int64_t` representation as faithful to every unbounded Quint `int`, or claiming complete conformance from native-only fixture tests. |

No technology decision is required to complete this spike. Useful next experiments are to connect the separately tested evaluator bridge to these generated types, express bindings/identity in the contract vocabulary, choose explicit numeric limits or a faithful representation, and repeat with two unrelated full behavioral contracts and realistic retained state. Keep production direct calls and validation stepping separate unless a concrete requirement demands otherwise.

## Reproduce

From the repository root, with the [prerequisites](../README.md#replay) installed:

```sh
cd experiments/protocol
bash scripts/reproduce.sh --samples 9 --target-ms 125
```

The script performs real Quint typechecking, deterministic generation and negative probes, three pure Quint tests using the TypeScript evaluator backend, observer checks with and without ASan/UBSan, native fixture/sanitizer checks, negative compilation, native/Python result cross-checks, compiler inspection, and controlled benchmarking. The backend used for those pure model tests is not an evaluator request/reply bridge.

Key individual commands (in `experiments/protocol/`, after the full run):

```sh
quint typecheck spec/contracts.qnt --out generated/quint-ir.json
python3 scripts/generate.py generated/quint-ir.json generated/protocol.hpp
python3 scripts/check_generation.py
quint test spec/contracts.qnt --main Store --backend typescript --seed 1
quint test spec/contracts.qnt --main Client --backend typescript --seed 1
quint test spec/contracts.qnt --main Sensor --backend typescript --seed 1
c++ -std=c++20 -O2 -Wall -Wextra -Werror -pedantic observation/check.cpp -o observation/build/check
observation/build/check
make -C native test sanitize
python3 native/run.py --samples 9 --target-ms 125
```

Primary artifacts: `generated/quint-ir.json`, `generated/protocol.hpp`, `results/reproduce.log`, `native/evidence/results.json`, `native/evidence/build-and-checks.txt`, `native/evidence/bad-provider.txt`, `native/evidence/disassembly.txt`, and [the native report](native/RESULTS.md). Assembly word comparison is AArch64-specific. A rerun replaces the local benchmark evidence and log, not the [recorded measurements](../recorded/protocol.json).

## Reciprocal review

The liaison inspected the native runtime, providers, caller-instance lifetime, tests, benchmark, independent reference, flags, and assembly extraction. That review caught an initial test reconstructing the Client rather than keeping the same caller across runtime replacement; the test was corrected and normal/sanitized runs and result/assembly cross-checks rerun.

The native teammate independently regenerated the real Quint interface, reran the observer and sanitizer tests, and reviewed the generator and unrelated Sensor. That review found synthetic sum-wrapper name collisions, generated-namespace name collisions, and empty-record unused-parameter compilation failures. They were fixed, given real-Quint negative/compile regression probes, and rechecked. Final agreement and evidence rechecks are recorded in the team completion report.
