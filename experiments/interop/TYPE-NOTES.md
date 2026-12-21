# Quint 0.34.0 type discovery

## Public interfaces

The installed, unmodified package exposes structural types through both the CLI and its public JavaScript package root. These commands were executed in this directory:

```sh
quint typecheck discovery-types.qnt --out discovery-cli-types.json
node type-discovery.cjs discovery-types.qnt > discovery-public-types.json
```

The CLI output contains `stage`, `warnings`, `modules`, `table`, `types`, `effects`, and `errors`. The successful probe has no errors. Declaration IDs connect the IR declarations to the inferred type/effect maps.

`type-discovery.cjs` uses only these public exports:

```js
const mainPath = quint.fileSourceResolver().lookupPath(dirname, basename);
const parsed = quint.parse(quint.newIdGenerator(), filename, mainPath, source);
const [errors, analysis] = quint.analyzeModules(parsed.table, parsed.modules);
```

`analysis.types` is a `Map<bigint, TypeScheme>`. A type scheme contains `.type`, `.typeVariables`, and `.rowVariables`; the latter two are sets. Public `typeToString` and `typeSchemeToString` render metadata for inspection. `analyzeModules` can mutate the parsed IR and lookup table in memory; this does not modify the installed package.

Type aliases are declarations with `kind: 'typedef'`, a `.name`, optional `.params`, and a `.type` when defined. State variables have `.typeAnnotation`. Types are structural objects with a `.kind`; record, tuple, and variant fields use rows. Function/map types use `kind: 'fun'` with `.arg` and `.res`. Operator signatures use `kind: 'oper'` with `.args` and `.res`.

The probe discovers records, tuples, variants (including no-payload variants), lists, sets, map types, aliases, parameterized aliases, and a polymorphic operator. Alias expansion is still necessary: an inferred signature can contain `kind: 'const', name: 'Input'`, and nested `List[Item]` can retain `Item`. `type-discovery.cjs` demonstrates recursive local alias expansion and substitution without application field names.

The helper is an inspection probe, not a complete interface compiler. It scopes aliases to the selected module, preserves unresolved opaque types and generic variables, and rejects recursive aliases. Imported/qualified alias resolution, arbitrary module instantiation, and production-grade schema validation are not established by this probe.

## Runtime versus type metadata

The public package root does **not** export the evaluator. Its `Builder` export is an IR test builder, not an application runtime. The working host imports `Evaluator`, RNG, and trace-recorder code by internal package paths. Those paths and signatures are version-sensitive and not evidence of a supported embedding API.

The evaluator interface has synchronous expression evaluation and state advancement, not a documented native-callback registration or suspension API. In this experiment, `Call` and `Return` are ordinary Quint sum constructors. The external host interprets the yielded value after an action commits, invokes the native dependency, then evaluates `resume` with the actual reply. A synchronous native outer call spans several committed evaluator actions; it is not one evaluator invocation suspended inside a native call. No callback executes real effects during model evaluation or speculative checking.

## Breadth and limits

| Layer | Established scope |
| --- | --- |
| Public type metadata | The broader type families listed above, including generic variables and rows |
| `quint-host.cjs` boundary codec | Safe JSON integers, booleans, strings represented as literal IR nodes, finite lists, closed records, payload variants, concrete local aliases |
| Current host omissions | Tuples/unit payloads, sets, maps, open/polymorphic rows, opaque types, general imported aliases/type applications, arbitrary-precision integer transport |
| Native caller | Generic `Call`/`Return` JSON transport only; it does not know the model schema or judge application results |
| Native dependency | A real, fixture-specific implementation of the agreed typed accumulator service; persistent `calls` and `total`, configured bias |

Metadata alone does not identify configuration, persistence versus volatility, input/result/effect roles, dependency bindings, instance identity, scheduling, or rollback policy. The proposed names `init`, `start`, `resume`, and `out` supply explicit interface conventions; they are not built-in Quint declarations. A generic validator still needs those conventions and a defined boundary-value subset.

Input data is represented as fresh, schema-checked public Quint IR nodes. It is not interpolated into Quint source: Quint 0.34 strings do not interpret JSON escapes the same way, so source rendering would corrupt backslashes or reject quotes. Independent rechecking also found that Node 24's `readline` splits raw Unicode line/paragraph separators inside otherwise valid JSON. The final transport uses literal LF framing instead; the fix passed independent native roundtrips containing both separators, controls, quotes/backslashes, Unicode, an unpaired surrogate, and code-like data.

JSON collections are finite at the boundary. Metadata does not establish finite model state, exhaustive input generation, or exhaustive conformance. Safe-integer checks constrain this experiment, not Quint's mathematical integer semantics. Native process framing/parser limits are demonstration limits, not production hardening claims.

## Evidence

- `discovery-types.qnt`: independent metadata fixture.
- `discovery-cli-types.json`: public CLI output.
- `discovery-public-types.json`: public API catalog and local alias expansion.
- `type-discovery-selftest.cjs` / `type-discovery-selftest.log`: assertions over public metadata and local/parameterized alias expansion.
- `native-selftest.py` / `native-selftest.log`: persistent native state, actual blocking caller, escaped keys/strings, negative arithmetic, malformed types/framing, safe-integer bounds.
- `test-interop.cjs` / `test-interop.log`: end-to-end check of both models.
- `peer-ir-codec-review.cjs` / `peer-ir-codec-review.log`: independent recheck of literal IR, Unicode LF framing, complete native logs, and strict schemas.
- [Recorded results](../recorded/interop.json): the original mixed-path observations.

Reference: Quint v0.34.0 documentation, public typecheck JSON output and `--out` example: <https://github.com/quint-co/quint/blob/v0.34.0/docs/content/docs/quint.md>.
