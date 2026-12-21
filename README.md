# Semantiscope

Semantiscope aims to let people review software behavior by reading a
[Quint](https://quint.sh/) specification and the evidence that a program follows
it, without reading the implementation or a separate test suite.

**Status: design phase.** This README is the project charter. See the
[programming model](DESIGN.md) and the [component protocol draft](PROTOCOL.md)
for the current design.

The [feasibility experiments](experiments/README.md) tested the central
constraint with two small applications. One validator checked both against
Quint, using the same compiled consumers with either a native or a modeled
store. These are bounded experiments, not a production runtime.

## The review contract

Humans and agents specify what the program may do, what it must do, and what
callers can observe. Quint is the only source of intended application behavior.
The same transition rules define the model to check, the histories to generate,
and the outcomes permitted during replay. That includes rejected requests and
any effects they have on state.

## Implementation freedom

Agents choose how to implement the approved behavior. Semantiscope should
constrain that choice only as required by the contract or by automatic
conformance testing. For example, a Quint transition that updates one map
entry does not require the program to copy the whole map.

The goal is for production runs to incur no overhead solely for validation.
Optimizations that preserve the contract need no specification changes. If
implementation exposes an ambiguity or requires a change in behavior, the
agent brings it back for review in Quint.

## Development cycle

1. **Design and verify the specification.** A human and an agent define state,
   transitions, observable results, safety invariants, and progress requirements
   with their assumptions. They can write explicit histories in Quint as user
   stories or regression cases. A story can show that a user *can* finish a
   task. A liveness property asks whether the task *must eventually* finish
   under the stated assumptions. Check the model, examine counterexamples, and
   revise it until the human approves the contract.
2. **Implement and check conformance.** An agent designs the program so its
   state and operations correspond to the model. Semantiscope replays both
   generated histories and explicit stories against the actual program, then
   returns observations to Quint. Each observed transition and result must be
   permitted by the specification. The agent fixes discrepancies and repeats
   validation. Changes to the contract return to step 1.

## One component at a time

A component provides operations to its callers and can use other components as
services. Each component has its own Quint contract and conformance evidence.
This applies to runtime services as well as applications.

Develop, review, and approve one component at a time. Keep its dependencies
pinned to approved versions. If a dependency needs to change, pause work on
its consumer and put the dependency through its own development cycle first.

When replacing behavior that other components use, keep each review to one
phase:

1. **Expand.** Add the new behavior to the provider. Check that existing
   guarantees still hold, including in states the new operations can reach.
2. **Migrate.** Move one consumer at a time to the new behavior. Keep both
   interfaces available throughout the migration.
3. **Contract.** Remove the old behavior in a separate review only when no
   supported consumer depends on it.

**Every approved step must leave the system valid.** A reviewer must never
have to rely on a future change to make the current one correct.

## No application-specific test glue

The acceptance criterion is simple: **given a Quint specification and a program
that follows Semantiscope's conventions, the same unmodified infrastructure
can validate the program.** A second, unrelated application must require no
new adapter, mapping file, test driver, or custom verdict logic.

Programs conform to a common interface. Supporting arbitrary legacy interfaces,
reverse engineering implementations, and comparing software revisions are out
of scope.

## Evidence for reviewers

Evidence should identify the component version and the dependency versions
used. A reviewer should be able to see what was checked, under which assumptions
and bounds, and what remains untested. A failure should include a reproducible
history in the model's vocabulary, the permitted outcomes, and what the program
actually did.

Model checking establishes properties of the model within the scope checked.
Replay checks the executions observed, not every possible program execution.
Independent tools such as Valgrind, AddressSanitizer, and UndefinedBehaviorSanitizer
can check for implementation faults outside the behavioral specification.
