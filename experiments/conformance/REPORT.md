# Conformance spike

## Result

**Demonstrated: a single unmodified boundary validator can check two independent applications against executable Quint contracts, including incorrect rejection state before commit.** This is a finite, synchronous composition-boundary prototype, **not** an implementation of the complete programming model or a general Quint coroutine interpreter.

## Mechanism

1. `dml.qnt` and `bank.qnt` independently specify concrete `Input`, `Result`, `State`, and `Protocol = Call(Input) | Return(Result)` types. Their `transition` functions define behavior. `accepts` applies those same functions to observations. Stories and finite random request domains are also declared in Quint.
2. `quint run` generates a story or seeded history. `replay.py` reads **only** its typed `Call` inputs. It ignores the trace's model states and expected replies when observing/checking the implementation.
3. The runner invokes an ordinary production factory, then `Program.call(request)`. The same `boundary.Runtime` executes both applications: an application generator yields `Call(service, request)`, receives the provider's synchronous reply, and yields `Return(result)`.
4. The storage component, not the runtime, implements begin/stage/commit/abort. Rejection is just a returned value and has no implicit rollback policy.
5. `Runtime.snapshot()` generically deep-copies every component's actual `.state`. Store reads and writes operate on these authoritative lists; app flags/counters are authoritative records. There is no model-to-program state projection or alternate expected-state store.
6. At each completed outer call, the unchanged runner asks the real Quint evaluator:

   ```text
   accepts(observed_before, Call(actual_input), Return(actual_result), observed_after)
   ```

   Initial state is also checked in Quint. A false verdict stops execution immediately. Diagnostics call the contract's `transition` to show the permitted outcome. The replay implementation contains no application oracle.

The normal call path does not run Quint, serialize values, record replay history, or take snapshots. Tests execute both production stories with snapshotting patched to raise. Normal `RefWriter`/`BankBatch` instances have no fault-selection attributes or branches; deliberately incorrect subclasses live in `mutants.py` and are selected once by the demo factory.

### Important protocol limitation

The **program** genuinely performs nested, resumable `Call`/reply/`Return` execution through its production runtime. The **Quint model** emits a typed `Call` per outer transition and validates the actual typed `Return` using `accepts`; its `transition` computes a combined app/store outcome. Generation is completed before replay. It does **not** suspend a general model coroutine at an internal dependency call and resume that model generator with the actual provider reply. The typed protocol declaration is executable, but it does not establish that larger interpreter hypothesis.

## Reproduce

Installed tools used: Quint **0.34.0**, Python **3.12.3**, Node **v24.22.2**. Quint's TypeScript backend is selected explicitly. Only Python's standard library is needed.

```sh
cd experiments/conformance
python3 run_demo.py
```

The command typechecks both contracts (**pass**), runs **19 unit tests (all pass)**, then runs the complete matrix (**exit 0**). It writes exact commands, exit codes, stdout/stderr, tool versions, and SHA-256 hashes of all Python/Quint source files to `artifacts/demo/summary.json`. Every replay writes the observed history, every Quint verdict expression/output, model-generation command, and model ITF trace alongside it. Hashes identify the tested source, not just an unversioned project name.

Individual examples (in `experiments/conformance/`):

```sh
# Correct DML writer, including rejected commit.
python3 replay.py --contract=dml.qnt --program=apps:dml_program \
  --output=artifacts/example-dml.json

# Same runner, unrelated application's normal production factory.
python3 replay.py --contract=bank.qnt --program=apps:bank_program \
  --output=artifacts/example-bank.json

# Stop a correct history at the rejecting step, without any commit.
python3 replay.py --contract=bank.qnt --program=apps:bank_program \
  --steps=3 --output=artifacts/example-prefix.json

# Expected exit 1: lost staged update is detected on step 3, before commit.
python3 replay.py --contract=dml.qnt --program=apps:dml_program \
  --fault=lost_staged --output=artifacts/example-lost.json

# Generated history, not a host-language hand-written story.
python3 replay.py --contract=bank.qnt --program=apps:bank_program \
  --mode=generated --seed=19 --steps=32 --output=artifacts/example-generated.json
```

Runner exit codes: **0** conforming observed history; **1** nonconforming result/state or missing protocol `Return`; **2** infrastructure/evaluation error. A program exception records the failing request and available actual state, but is identified as a protocol failure, not fabricated as a boolean Quint result. Quint errors/non-boolean output cannot become passing verdicts.

## Observed evidence

The reproducible matrix contains **20 runs, 234 checked outer calls**: ten conforming runs and ten deliberately nonconforming runs. This includes six generated histories: both apps × seeds **1, 7, 19**, each **32** calls (**192** generated calls). Every generated model trace also checks its `safe` invariant; this is simulation, not exhaustive model checking.

Generated coverage is intentionally small and rejection-heavy, not claimed comprehensive:

| Generated calls | Requests observed | Selected results observed |
| --- | --- | --- |
| DML: 96 | All 6 declared candidates; 13 begin, 73 set-ref, 10 commit | 5 successful stages, 1 successful commit; missing ref/object, poisoned writer, inactive writer, already-active rejection |
| Bank: 96 | All 8 declared candidates; 8 begin, 74 pay, 14 commit | 6 successful stages, 6 commits; 12 overdrafts, 7 unknown-account cases, 1 invalid-amount case, inactive/already-active rejection |

These inputs come from Quint's nondeterministic `step` over each contract's finite `requestDomain`, not a Python history generator. The explicit stories supply the deliberate stage-then-reject-then-commit causal coverage.

The two explicit histories are declared in Quint:

| Boundary | DML writer | Bank batch |
| --- | --- | --- |
| Begin | Published `main=B`; stage a copy | Published `alice=100,bob=0`; stage a copy |
| Valid stage | Staged `main=C`, published remains `B` | Staged `70/30`, published remains `100/0` |
| Rejection | Missing ref rejects; `poisoned=true`; staged `C` preserved | Overdraft rejects; `rejections=1`; batch active; staged `70/30` preserved |
| Commit | Rejects, clears writer, published remains `B` | Publishes only the affordable payment: `70/30` |

Both correct full stories pass, as do both correct three-call prefixes ending immediately after rejection.

| Seeded implementation fault, each app | First failing call | What the actual observation exposes |
| --- | --- | --- |
| `wrong_result` | 3: rejecting request | Reports success where the contract requires rejection |
| `wrong_state` | 3: rejecting request | DML staged value changed to `B`; bank staged source balance changed to `71` |
| `erroneous_rejection` | 2: valid staging request | Spurious rejection; intended valid stage absent |
| `lost_staged` | 3: rejecting request | Erroneous abort/reopen loses previous staging: `B` or `100/0` |
| `poison` | 3: rejecting request | DML writer incorrectly remains usable; bank incorrectly closes/aborts its batch |

All ten mutants fail on their **first affected boundary**. Evidence contains exactly two or three observations, respectively: no later commit was invoked to expose the error. DML `wrong_state` and `lost_staged` intentionally have the same final observation in this one-ref universe, although their implementations differ. The bank distinguishes those outcomes.

The actual and model histories are separate artifacts. For example:

- `artifacts/demo/dml-poison-story-1-4.json`: actual `poisoned=false`, permitted `true`, failure on call 3.
- `artifacts/demo/bank-lost_staged-story-1-4.json`: actual staged `100/0`, permitted `70/30`, failure on call 3.
- `artifacts/demo/bank-none-story-1-3.json`: correct rejected-step state without a commit.
- `artifacts/demo/summary.json`: complete result matrix, reproducible commands, and source hashes.

## Application-specific declaration and glue audit

| Artifact | Application-specific material | Role / trust implication |
| --- | --- | --- |
| `dml.qnt`, `bank.qnt` | Concrete data types, initial values, transition rules, stories, finite request domains, invariants | Approved-contract candidates and **only behavioral verdict source**. Histories are model declarations, not Python drivers. |
| `apps.py` | Independent application algorithms, immutable initial composition/configuration, factories | Actual program under test. No contract/replay imports. Both factories bind the same real storage implementation through the same `Program` constructor, with separate initialized instances. These are production composition declarations, not validation mappings. |
| `mutants.py` | Deliberately wrong application subclasses | Experiment inputs, never verdicts or state-observation adapters. Calls still use the real store. |
| `boundary.py` | None | Same runtime and direct-state observation for all components; no domain fields or app-name branches. |
| `replay.py` | None | Same factory loader, ITF input reader, serializer, observer calls, and Quint verdict path. Module name follows contract filename by convention. No special cases for either app. |
| `run_demo.py` | Two file/factory names; generic fault/seed matrix | Experiment orchestration only. It checks expected seeded-failure location, not allowed app behavior. Adding another conforming factory/contract needs another invocation, not a driver/projection/verdict change. |
| `test_apps.py` | Hand-written stories and storage expectations | **Application-specific smoke tests are present and explicitly not conformance evidence/oracles.** They additionally demonstrate normal execution with snapshots disabled. Removing these tests does not change any live replay verdict. |
| `test_boundary.py`, `test_replay.py` | Synthetic generic components/observations | Infrastructure unit tests, not substitute application contracts. |

There is no separate mapping file or application-specific `snapshot` implementation. `.state` completeness is an inspected programming convention here, **not mechanically enforced against arbitrary Python code**. Factories/bindings and initialization are manually maintained; no interface/schema generation or single-source binding/version declaration was built.

## Classification and limits

| Classification | Finding |
| --- | --- |
| **Demonstrated** | One unmodified validator and one normal synchronous production runtime check both independent apps; executable Quint decides completed-call state/result verdicts; actual retained app/store state is observed; rejection preservation/poison differences are caught immediately. |
| **Feasible but unproven** | A general model coroutine interpreter; nested independently specified dependency composition; model-driven resumption with real replies; consumer isolation against a modeled store; store's own Quint conformance; nondeterministic legal outcomes with generated-history rebasing; larger data/type universes; durable storage/restarts; progress properties, concurrency, scheduling and external effects. |
| **Requires design changes / interface decisions** | The design must make boundary-role discovery, supported value encoding, retained-state ownership/completeness, generated host types, and shared contract/version/instance bindings precise. This spike's explicit export naming conventions and manually duplicated bindings are not an implementation of those unspecified interfaces. No contradiction requiring a change to the synchronous/no-implicit-rollback hypotheses was found. |
| **Infeasible under current constraints** | No impossibility of the proposed finite synchronous slice was found. However, finite replay plus voluntarily exposed Python `.state` cannot establish every execution's correctness or prove the absence of hidden authoritative state. Those stronger claims would need additional verification/enforcement assumptions. |

Specific bounds and exclusions:

- In-memory store; publication is **not** demonstrated crash durability. Transactions are explicitly implemented by the storage component, never supplied by the runtime.
- One ref, two object names, two accounts; ordered entry lists are the declared authoritative representation, not optimized maps. Finite request domains include invalid/missing cases, but do not exhaust all integers/strings.
- Transport supports nonempty records, lists, booleans, integers, and **printable ASCII strings excluding double quotes and backslashes**. Unsupported characters fail closed: cross-review found Quint 0.34.0 does not interpret JSON string escapes losslessly, so the prototype deliberately rejects Unicode/control/escaped strings rather than silently changing values. No generic maps/sets, tuples, arbitrary sum payloads, empty records, or generated host-language type enforcement. The `Call`/`Return` sum is handled by the common protocol convention.
- Concrete `Input.op` fields are strings rather than closed operation variants. Unused request fields carry empty values. Python annotations are not a generated proof of correspondence with Quint types.
- Model contracts describe the combined app+store boundary. **All replay dependencies were executed** using the actual store; none were replaced by a separately approved modeled dependency. Runtime/provider Python unit tests do not substitute for the missing storage Quint contract or consumer-isolation run.
- No arbitrary legacy adapter support, liveness proof, exhaustive exploration, application crash injection, callbacks, dependency cycles, concurrent callers, or network/clock/environment effects.
- The prototype uses the Quint CLI evaluator as a trusted oracle and deep-copy state inspection as trusted infrastructure. This is reproducibility/conformance evidence for these observed histories, not a proof of implementation correctness.

## Cross-check

Both teammates read the requirements and independently checked contract/application agreement. The liaison reviewed and ran the runtime/application tests, then reviewed the normal/mutant separation and reran the final matrix. The second teammate independently reviewed `replay.py`, both contracts, and the orchestration, and independently replayed both correct stories, all ten faults, and generated histories. Findings about unknown-operation guards, preserving crashed-call evidence, removing normal-path fault-selection branches, and non-lossless Quint string escaping were fixed and substantive changes rechecked before agreement. Independent full-matrix evidence is in `artifacts/independent-demo/summary.json`. Both final executions passed 19 unit tests and produced identical source hashes, statuses, first-failure steps, actual observations, and Quint verdict expressions/outputs for all 20 runs. A final hash check confirmed the delivered sources still match both manifests.
