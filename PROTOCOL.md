# Local component protocol

**Review draft.** This is a proposal for the first Quint protocol model, not
an approved API or wire format. It builds on the [programming model](DESIGN.md).

**Agreed rule: validate every component return.** During replay, check each
completed call against the returning component's Quint contract before
delivering the result to its caller. This includes nested calls and rejected
requests. The caller chooses which dependency calls to make and in what order
unless its own contract constrains that choice.

## Scope and declarations

Start with one external request at a time, synchronous local calls, and a
finite tree of instances. A component may call a dependency repeatedly. No
callbacks, shared instances, concurrent requests, restarts or external effects
in this first model. A component can still retain work across requests.

Each instance has a contract, an implementation and a distinct identity.
Its contract declares:

- **Own state**: all logical values the instance retains between calls.
- **Input and result**: typed requests and replies, including rejections.
- **Required operations**: named dependencies and the contracts they require.
- **Initial and transition predicates**: the states and outcomes Quint permits.

Before initialization, bind each dependency name to one instance of the
required contract at an approved version. Keep bindings fixed for a history.
Record which instances use executable models and which use independent
implementations. A matching type signature alone does not establish that two
providers implement the same behavior.

For an instance `c`, let `S(c)` denote its own state together with the state
of each bound dependency, recursively. This is a logical value for reasoning
and observation, not a requirement to copy the tree. Each instance can change
only its own state directly. A consumer uses operations, not the validator's
access to dependency state.

## Calls and returns

A frame records the active instance, the request, and where to resume. Frames
form a stack. Only the top frame runs. A waiting caller cannot issue another
call until its provider returns.

| Event | Rule |
| --- | --- |
| Initialize | Establish the instance tree's state from the declared configuration. Before the first request, check the composed initial predicate. |
| Start | With an empty stack, deliver a typed request to the root and push its frame. |
| Call | The current frame supplies a dependency name and typed input. Suspend it and push a frame for the bound provider. |
| Return | The top frame produces one typed result. During replay, validate the transition before popping the frame. If the check passes, deliver the actual result to the waiting caller. |

A nested call is part of the enclosing operation, not another external
request. A rejected result follows the same return rule as a successful one.
**Popping a frame never restores earlier state.** If a caller needs to undo a
change, its contract must specify how, for example by calling a storage
component's abort operation.

These rules describe logical control flow. Native frames can be ordinary
function calls. A Quint component can instead yield a `Call` value, retain a
continuation and resume with the actual reply. Only a selected, committed
model step can trigger a real call. Exploring alternatives in a simulator or
model checker must not invoke a live provider.

## Validation at a return

For each frame, the validator observes `before = S(c)` on entry and
`after = S(c)` on return, before the caller resumes. It asks Quint whether

```text
(before, actual input, actual result, after) ∈ transitions(c)
```

For a porcelain call that invokes plumbing, which in turn invokes storage,
check storage first, then plumbing, then porcelain. If plumbing calls storage
twice, check each return separately. A failing check stops replay before an
enclosing call can hide the discrepancy. Passing both storage checks does not
establish that plumbing used the results correctly.

The enclosing check spans all nested calls and includes their retained
changes. Do not replace a program's state or reply with a predicted one.
The first exercise uses deterministic contracts; a model with multiple
outcomes must keep the entire accepted prefix consistent.

| Observation | Verdict |
| --- | --- |
| Quint permits the transition, including any rejection state | Continue with the actual result and state. |
| Quint excludes the transition | Stop at that frame. Report the call path, request, before-state, permitted outcomes and observed result and state. |
| The binding, protocol, observation or evaluator fails | Stop without a passing verdict. Report the failure separately from a domain rejection or a negative Quint verdict. |

A history passes only if initialization and all required checks pass, every
request completes and the stack is empty. A bounded replay says nothing about
whether an unfinished operation will eventually complete.

## Worked example: a missing ref

After staging `main = C` over published `main = B`, the caller asks the ref
service to update a nonexistent ref. In the [experimental contracts](experiments/vertical/contracts.qnt):

1. The store receives a lookup and returns `missing`. Its staged and published
   values must be unchanged. The store is not responsible for writer policy.
2. The ref service receives that reply, marks its writer poisoned and returns
   `missing_ref`. The composed check requires the poison flag **and** the
   unchanged staged and published values.
3. A later commit request causes the ref service to call abort and reject the
   commit. The explicit abort discards the staged change, not the earlier
   rejection.

The [consumer fault](experiments/recorded/dml-native-fault-consumer-rejection.json)
passes the lookup check but fails the enclosing check. A separate
[storage fault](experiments/recorded/dml-native-fault-provider-state.json)
fails during the earlier successful-looking write, before the caller resumes.

## Boundary of the evidence

The [integrated experiment](experiments/vertical/REPORT.md) exercised one
consumer and one store at a time. The host supplied the model's initial values
and checked their retention; it did not test independent initialization from
configuration. The [interoperability experiment](experiments/interop/REPORT.md)
separately exercised a Quint caller resuming after native replies. Neither
experiment establishes arbitrary nesting or a way to enforce that implementations
disclose all retained state.

## Open question: observable call sequences

How should Quint express a requirement on the calls themselves? For example,
an implementation can skip a redundant read if its contract constrains only
the result and retained state and both remain correct. If every read must
produce an audit entry, omitting one may change the permitted outcome. The
validator must not infer a required call sequence from a sampled execution.
