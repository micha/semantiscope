# Feasibility experiments

**Start with the [integrated experiment](vertical/REPORT.md).** Can a native
consumer use either a Quint model or an independent native implementation of
its dependency, without changing the consumer or the validator? For two small
consumers and one store, yes. These are research artifacts, not a production
runtime, a stable interface, or a choice of implementation language.

## What the experiments established

| Experiment | Evidence | Limit |
| --- | --- | --- |
| [Quint interoperability](interop/REPORT.md) | A compiled C caller invoked a Quint component. A real C dependency's reply determined whether Quint made a second call or returned. | The model explicitly represents where to resume. The host cannot infer calls from an arbitrary specification. |
| [Native protocol](protocol/REPORT.md) | Quint declarations generated native types and observation metadata. A static nested call and hand-flattened code compiled to the same 39 AArch64 instructions. | A small scalar benchmark, not a general cost guarantee. Dynamic dispatch retained an indirect call. |
| [Conformance](conformance/REPORT.md) | One validator checked a ref writer and a bank batch against Quint. It detected all ten seeded defects at the first affected call. | These Python programs used the same real in-memory store, not a replaceable modeled dependency. |
| [Integrated replay](vertical/REPORT.md) | Both native consumers ran unchanged with either store. The same validator checked actual results and retained state at both levels. | Fresh instances, one synchronous dependency per consumer, one writer, bounded data and histories. |

### Reading the integrated evidence

The [Quint contracts](vertical/contracts.qnt) define storage once. Both
consumer models use its transition rules. The [validator](vertical/validator.cjs)
initializes each instance from the model. During replay it sends only requests,
never the predicted state changes or replies. Quint judges the observations.
A match between two implementations alone would not establish that either one
meets the contract.

Across 20 composed and 10 direct storage runs, the validator checked 402 outer
calls and 332 nested calls. All eight runs with seeded defects failed at the
first affected boundary. Four infrastructure faults stopped validation
without a passing verdict. Three examples from the original runs:

- [Consumer defect](recorded/dml-native-fault-consumer-rejection.json): the
  writer correctly rejected a missing ref but failed to set its poison flag.
  The third call failed validation without a subsequent commit.
- [Provider defect](recorded/dml-native-fault-provider-state.json): the store
  reported success but staged the wrong value. Validation stopped before the
  consumer resumed.
- [Legal rejection](recorded/bank-quint-story-rejection-prefix.json): after
  an overdraft the batch stayed open, retained the earlier payment, and
  incremented its rejection count. The runtime did not impose rollback.

The native store provides independent implementation evidence. Checking the
Quint store against the same rules exercises the binding and value conversion,
not an independent implementation of storage. These runs do not prove that a
program has no hidden state, that all executions conform, or that published
values survive a crash.

## Replay

Run any command below from the repository root. The experiments are
independent. They write ignored build products and fresh evidence beside their
sources, not into `recorded/`. A nonzero script exit means the experiment did
not reproduce; expected negative controls are part of a successful run.

```sh
bash experiments/vertical/run-all.sh
bash experiments/interop/run-all.sh
bash experiments/protocol/scripts/reproduce.sh --samples 9 --target-ms 125
python3 experiments/conformance/run_demo.py
```

The recorded environment used Linux AArch64, the npm package
`@informalsystems/quint` **0.34.0** with `quint` on `PATH`, Node 24,
Python 3.12, Bash and GCC 16 (`cc` for C11, `c++` for C++20). The bridge
experiments locate the npm package via the real CLI path and import internal
TypeScript evaluator modules. A different Quint release or a wrapper script
may not work. Also needed: `which`, `file`, and, for the native benchmark,
Make, `taskset`, GNU binutils and AddressSanitizer/UndefinedBehaviorSanitizer.
Only the benchmark's instruction comparison depends on AArch64 disassembly.

For the integrated run, inspect `vertical/evidence/main/summary.json` and the
per-history reports it names. The [replay instructions](vertical/REPORT.md#result-and-reproduction)
also explain how to compare two fresh runs in the same checkout.

## Recorded results

The [interop observations](recorded/interop.json), [benchmark samples](recorded/protocol.json),
[conformance matrix](recorded/conformance.json), [integrated matrix](recorded/vertical.json)
and [independent comparison](recorded/vertical-crosscheck.json) preserve the
original findings. The archive omits build products, verbose logs and duplicate
traces. The conformance matrix retains versions, source hashes, counts and
per-run verdicts. Integrated paths are relative to `vertical/`; rerun to
regenerate the full traces. The archived shell launchers locate their own
directories instead of the original temporary workspace, so the original
`run-all.sh` hash in the integrated matrix differs from a new run.
