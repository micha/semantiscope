# Semantiscope programming model

The [project charter](README.md) sets the review and validation requirements.
The [local component protocol](PROTOCOL.md) is a proposal for review. The
[feasibility experiments](experiments/README.md) show which parts have been
tried and under what assumptions.

## Agreed direction

### Components and layers

A component provides typed operations to callers and can require operations
from other components. It has its own Quint contract, implementation, and
conformance evidence. Review one component at a time against approved versions
of its dependencies.

A component can be an application to the layer below it and a runtime service
to the layer above it. For example:

| Component | What its contract adds |
| --- | --- |
| Transactional storage | Snapshots, atomic publication, and rollback across typed maps |
| DML plumbing | Valid graph dependencies, objects, and references |
| DML porcelain | Rules for composing graph operations into repository workflows |

The porcelain specification uses the plumbing contract, just as the porcelain
implementation uses the plumbing implementation. Neither needs to know which
storage engine backs the maps. Semantiscope itself need not know what a graph
or a repository is.

Each layer must state the assumptions behind its guarantees. For example, if
porcelain integrity depends on callers never updating certain refs directly,
the composition must restrict those writes or explicitly assume that callers
respect the restriction.

### The protocol and the core

Components use the same typed call interface during ordinary execution and
validation. The protocol defines what a call means, not how it moves between
components. Native calls can compile down to direct calls. An executable
Quint model can serve as a provider through a generic bridge. A model that
also calls dependencies must express those requests and how to continue
from the replies. A predicate describing permitted outcomes alone cannot
supply that control flow.

This lets a team work against an approved executable contract before its
native implementation exists. The goal is to replace a provider by changing
its binding, without changing its callers, dependencies or validator.
Evidence must distinguish an execution using the model from a check of an
independent implementation.

Keep a service out of the core if an ordinary component can specify and
provide it. The bridge interprets the protocol; it does not define policies
for storage, cancellation, retries or recovery.

### What a component declares

Quint defines both the intended behavior and the data that crosses the
component boundary. The programming model gives the following declarations
standard roles so the same infrastructure can drive unrelated components:

| Role | Meaning |
| --- | --- |
| Configuration | Parameters supplied at initialization |
| Persistent state | Logical values retained across restarts |
| Volatile state | Logical values retained between transitions in a running instance |
| Input | A caller request or an event from the environment |
| Result | The outcome returned to the caller, including rejection |
| Effect | A request for the runtime to interact with the environment |

Use concrete Quint data types for these values: booleans, integers, strings,
records, variants, tuples, and finite lists, sets, and maps. The exact type
subset and representation limits are open. The specification can use additional
mathematical constructs and bookkeeping for verification. A history generator's
aliases for prior results, for example, are not application state.

The implementation uses the declared logical state directly. It cannot keep a
different authoritative state and translate it into the model's vocabulary for
validation. Its physical representation is free to vary. Temporary values
discarded within a transition need not be declared.

### Execution and storage

The runtime initializes components, retains their state, and delivers inputs.
A transition determines the next state, result, and requested effects. The
runtime mediates external interactions. For example, a component can request a
network send and receive its completion as a later input. The implementation
cannot privately consult a clock or network that the validator cannot control.

Transactional storage is one example of a service. Its Quint contract defines
what it means to begin, commit or abort a transaction, including any ownership
rules. Consumers specify when to use those operations. A provider can back a
typed map with LMDB without exposing the engine to callers or turning every
lookup into an external event.

**Rejection does not imply rollback.** A caller that rejects a request after a
successful dependency call must account for the resulting state in its
contract. The core does not undo calls on the caller's behalf.

**A transition is not a storage transaction.** A writer can remain open across
several transitions. Its staged values and any flags that affect later calls
are logical state even before anything is published. Replacing the application
logic between transitions must not lose information while the runtime retains
this state. Restarting the runtime is different: only persistent state survives.

### Synchronous calls and long-running operations

**All component calls are synchronous.** The caller receives a result before
continuing. The operation itself can outlive the call. Its retained state and
subsequent transitions must be explicit in Quint.

For example, starting a transfer can return a typed handle identifying the
transfer in the component's logical state. The result means the transfer was
accepted, not that it succeeded. Later calls can use that handle to check
status, request cancellation, or retrieve the outcome. The handle is a logical
identifier, not a memory address.

The contract specifies what advances the operation: an explicit call, a
runtime-scheduled transition, or an environmental event. Checking status need
not advance the work. Any guarantee of eventual completion must state its
assumptions about scheduling and the environment. Synchronous calls do not
require a single-threaded implementation.

### What replay checks

The validator drives the implementation through its normal interface, using
generated histories and explicit stories from Quint. It observes the actual
logical state, result, and effects at each transition boundary. The same Quint
rules used to generate transitions decide whether that combination is allowed.
The validator needs no component-specific adapter, mapping file, test driver,
or custom verdict logic.

A generated history may sample one of several permitted outcomes. If the
implementation chooses another legal one, subsequent checks must follow a
model history consistent with what actually happened. A rejected request can
change state.

Validation must be able to inspect retained state. Production execution need
not run Quint, record histories, or materialize snapshots for comparison.
Component boundaries need not involve serialization or separate processes.

## Composing local calls

**Validate every component return during replay.** Check each dependency's
transition before its caller resumes. When the caller returns, check the
complete operation, including retained changes to its dependencies. The
caller chooses which operations to invoke and in what order unless its
contract says otherwise. See [validation at a return](PROTOCOL.md#validation-at-a-return).

### First exercise: two consumers of one store

The [integrated experiment](experiments/vertical/REPORT.md) uses two small
consumers with different responses to a rejected operation.

| Request | DML-style writer | Bank payment batch |
| --- | --- | --- |
| Begin | Open a writer with `main` at B | Open a payment batch |
| Stage a valid change | Move `main` to C in the writer | Stage an affordable payment |
| Submit a rejected change | Updating a missing ref poisons the writer | An overdraft leaves the batch usable |
| Commit | Reject, discard staged changes, keep `main` at B | Publish only the first payment |

The storage service supplies staging and publication. Neither rejection
changes the previously staged values. A poisoned writer cannot commit; the
bank counts the rejection and keeps the batch open. The same validator
detected defects in both consumers immediately after rejection, before any
commit. It did so with both the Quint store and the native store.

## Open questions

- How does the validator control and replay the order of scheduled work,
  environmental events, and concurrent requests?
- How should calls compose when a service requests an external effect or
  fails during commit?
- How do we express dependency bindings, instance identity, and access
  restrictions in Quint so no separate mapping file is needed?
- Which Quint values cross the boundary, and how do implementations use
  them? Host languages and interface generation remain undecided.
- How does the validator observe live state efficiently, and what minimal
  machinery must we trust to validate the runtime itself?
