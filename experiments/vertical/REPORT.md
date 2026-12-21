# Integrated native / Quint vertical experiment

## Result and reproduction

**Demonstrated within the bounds below:** one running experiment joins generated native types and observation metadata, an independently implemented native transactional store, an executable Quint store, two independent native consumers, and one unchanged Quint-verdict validator.

```sh
cd experiments/vertical
bash run-all.sh
```

Run from the repository root with the [prerequisites](../README.md#replay) installed. Outputs are local to `experiments/vertical/`. To cross-check a second build and run in that directory:

```sh
bash run-all.sh "$PWD/evidence/final-independent"
node compare-evidence.cjs
```

## Execution and contracts

1. `quint typecheck contracts.qnt --out generated/quint-ir.json` produces actual successful typed declaration output. `generate.py` derives `generated/contracts.hpp` and `generated/metadata.json` from it. The native build includes the generated records and member descriptors; its decoder and observer use those descriptors. The host uses the generated aggregate-component metadata to bind and observe instances. These outputs are not decorative schemas.
2. `contracts.qnt` defines deterministic `store::transition`, executable storage `initialize` / `execute` actions, and separate DML and bank contracts. **Both consumer transitions invoke the same storage transition**, including abort/commit behavior. Each module exports `initialAccepts`, `accepts`, `initial`, `story`, and a nondeterministic input-generating `step`.
3. `components.hpp` implements the native store and consumers independently of Quint. The store owns its generated `store::State`; consumers own generated `OwnState` records. Typed maps are ordered string-key/integer-value entry lists with explicit published/staged/active state. DML object IDs are integers 2 and 3; the bank uses integer balances. DML starts with `main=2`; bank starts with `alice=100,bob=0`; direct storage tests use all three entries.
4. The **same compiled `native` executable** runs each consumer with either provider: only provider binding changes. A native consumer emits a dependency `Call` and blocks. `runtime.cjs` dispatches it to the selected persistent provider, delivers its actual `Return`, and resumes the same native consumer. With the Quint binding this is an actual **native → executable Quint action → native** round trip. The provider's authoritative state is the Quint evaluator's retained `state` variable, advanced with committed actions, not host-simulated expected state. No native dependency is invoked while generating histories or evaluating contracts.
5. `validator.cjs` checks actual initial state and every completed outer call using executable Quint predicates. It also checks each real provider call's actual result and state against the storage contract **before resuming the consumer**. On a violation it stops at that boundary. Normal execution and observation/validation are separate; defect selection exists only in separate mutant/fault programs and orchestration.

### Generic observation and binding convention

`Input`, `Result`, and `State` are interface roles. A composed module additionally declares `OwnState`; its aggregate `State` fields name the local `OwnState` and required `module::State` records. The generator derives instance names and provider contract modules from those actual field declarations. The validator instantiates the declared components and assembles the aggregate by enumerating instance names; it contains **no DML/bank branches, field projections, per-application mapping files, request interpretation, or permitted-result logic**.

Native `Observe` serializes the generated member descriptors over the very records that normal code reads and mutates. Staged entries, active flags, poison, and rejection count are not reconstructed from an output trace. A rejected result does not trigger runtime rollback. Completeness of declared state remains an inspected programming convention, not a general enforcement theorem.

`model-provider.cjs` is also separately executable with the same Init/Call/Observe protocol. Its standalone protocol, schema identity, results, and retained state are checked by `test-evaluator.cjs`.

## Evidence

The final run manifest is `evidence/main/summary.json`; the independently rebuilt/rerun manifest is `evidence/final-independent/summary.json`. Per-run JSON records actual before/input/result/after values, Quint verdicts, initial observations, binding identities, generated schema ID, behavioral contract SHA-256, and native binary SHA-256. Inputs and generated model states are retained separately in `*-histories.json`; **only inputs** are replayed, never model answers or states as observations. Every same-consumer history has the same input hash with both bindings. The consumer executable identity is unchanged between bindings.

| Checked executions | Runs | Outcome |
| --- | ---: | --- |
| DML × native / Quint store, each with rejection-prefix story, full story, and three generated histories | 10 | All conform |
| Bank × native / Quint store, same history structure | 10 | All conform |
| Storage directly × native / Quint providers, same history structure | 10 | All conform |
| Consumer mishandles rejection, each consumer × each provider | 4 | All rejected at outer call 3 |
| Native store returns correct success but retains wrong staged value, directly and under each consumer | 3 | All rejected at first affected storage call, outer call 2 |
| Native store returns wrong result with correct state | 1 | Rejected at storage call 1 |
| Unavailable provider, malformed protocol, stale generated schema, evaluator resolution error | 4 | All fail closed as infrastructure errors |

**Totals:** 30 conforming runs, **402 outer** and **332 nested storage** conforming call boundaries; eight detected behavioral negative controls; four expected infrastructure failures; **zero unexpected failures**. Each generated history has 20 calls, with seeds 1, 7, and 19. Every sampled model state also passes its executable Quint `safe` invariant. Explicit rejection prefixes end at call 3, before a later commit could hide a defect.

On the correct rejection prefix, DML retains `poisoned=true`, staged `main=3`, published `main=2`, and an active writer. Bank retains rejection count 1, staged `70/30`, published `100/0`, and an active batch. The four rejection mutants return the **correct rejected result**, but leave DML usable or abort the bank batch; Quint rejects their actual retained state immediately. The broken native store likewise returns the permitted successful result but retains a wrong value: the storage predicate rejects it before the native consumer resumes. These are state-conformance checks, not trace comparison.

**Independence:** direct native-store executions plus native-store composition checks are independent implementation evidence against Quint. Executing the Quint store against a fresh Quint oracle is useful binding/codec/self-consistency evidence, **not an independent implementation of the provider**. Matching native/Quint traces alone is not treated as conformance.

## Generated versus handwritten audit

| Source | Role |
| --- | --- |
| `contracts.qnt` | Handwritten intended behavior, concrete types, initial states, stories, input domains, invariants. Sole behavioral verdict source. |
| `generate.py` | Generic typed-IR generator copied into this directory and extended with mutable reflection and declaration-derived composition metadata. No application field table. |
| `generated/*` | Reproducible actual Quint typed IR, generated C++ records/descriptors/interface identities, and generated component/type metadata. |
| `components.hpp`, `native.cpp` | Handwritten independent normal native semantics and component factory selection. Consumers call the common typed storage interface. No oracle imports or fault selection. |
| `json.hpp` | Generic framing/parser and descriptor-driven typed decoding/observation; no application fields. |
| `evaluator.cjs`, `model-provider.cjs` | Generic typed literal-IR conversion and pinned evaluator integration; provider commits declared Quint actions. No handwritten storage algorithm. |
| `runtime.cjs`, `validator.cjs` | Generic protocol, instance dispatch, direct state enumeration, and Quint verdict calls. Binding derives from generated declarations; no application adapters. |
| `mutants.cpp`, `fault-endpoint.cjs`, `run-experiment.cjs` | Separate defect injection and experiment selection. Orchestration asserts expected detection locations, not permitted application behavior. |
| `test-*` | Infrastructure selftests: deterministic generation, unsupported-input rejection, typed codec, evaluator state/actions, standalone provider, and fail-closed controls. Not replacement behavioral oracles. |

## Reciprocal verification

Both teammates reviewed the other's implementation and independently reran the integrated experiment. The liaison reviewed the actual type-output generator, contracts and storage reuse, evaluator/codec, committed-action provider, and infrastructure selftests. The second teammate reviewed native algorithms against the contracts, descriptor-based authoritative observation, generic binding/runtime/validator, and orchestration. Both inspected rejection-prefix state and all eight first-failure controls. Substantive fixes—mutable/const descriptor deduction, native successful-put result fields, strict-warning cleanup, and the standalone provider schema handshake—were rechecked.

Both final complete `run-all.sh` executions rebuild from actual typechecking, run generator/evaluator/codec/fail-closed tests, and produce the same source hashes, statuses, input hashes, failure steps/boundaries, actual observations, and binding binary identities. The original team also ran a separate codec check under AddressSanitizer and UndefinedBehaviorSanitizer; the replay script does not run that check. This report records agreement only after reciprocal review and the final rerun.

## Bounds and recommendation

- Finite, synchronous, in-memory, single-writer execution; publication is **not crash durability**. Fresh instances per history; no restarts, concurrency, scheduling, environmental effects, callbacks, cycles, or liveness proof.
- One root and one storage dependency per composition; no general multi-provider or nested dependency topology is claimed. Bindings and representation roles are explicit experimental conventions, not approved production design.
- Native interface generation supports more shapes than this executable codec; the integrated boundary exercises only named records, finite lists, booleans, strings, and safe integers. Native integers are `int64_t`, but the wire/evaluator domain is restricted to exact JavaScript-safe integers. Arbitrary maps/sets/sums/tuples and unbounded arithmetic are not demonstrated end to end. Unsupported boundary values fail closed.
- Operations use string discriminants, not generated closed operation variants. Shared integer-valued storage is a deliberately small typed slice, not evidence for all DML graph/object types or heterogeneous maps. Only the declared finite request domains and recorded explicit histories were sampled; no exhaustive correctness claim.
- Quint internal evaluator APIs are used and explicitly pinned to 0.34.0. Quint, generator, codec, dispatcher, compiler, and state-completeness convention remain trusted infrastructure. No automatic interception of arbitrary native functions, direct zero-copy ABI, or production-overhead claim is made.
- Host plumbing and deployment factories are handwritten, but their behavioral answers are not. The models and native semantics are still independent artifacts that require review; code generation does not prove correspondence.

**Recommendation:** this finite joined experiment supports further design review of declaration roles, state completeness, binding/version identity, and a supported type subset. It does not select production technologies or settle the broader open questions. No acceptance goal in the agreed bounded slice is known unmet; stronger generality, exhaustive assurance, and durability remain unverified.
