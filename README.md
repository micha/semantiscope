# Semantiscope

Semantiscope aims to let people review software behavior by reading a
[Quint](https://quint.sh/) specification and the evidence that a program follows
it, without reading the implementation or a separate test suite.

**Status: project charter.** The programming model and validation infrastructure
remain to be designed.

## The review contract

Humans and agents specify what the program may do, what it must do, and what
callers can observe. Quint is the only source of intended application behavior.
The same transition rules define the model to check, the histories to generate,
and the outcomes permitted during replay. That includes rejected requests and
any effects they have on state.

Agents decide how to implement the approved behavior. If implementation exposes
an ambiguity or requires a change in behavior, the agent brings it back for
review in Quint.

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

## No application-specific test glue

The acceptance criterion is simple: **given a Quint specification and a program
that follows Semantiscope's conventions, the same unmodified infrastructure
can validate the program.** A second, unrelated application must require no
new adapter, mapping file, test driver, or custom verdict logic.

Programs conform to a common interface. Supporting arbitrary legacy interfaces,
reverse engineering implementations, and comparing software revisions are out
of scope.

## Evidence for reviewers

A reviewer should be able to see what was checked, under which assumptions and
bounds, and what remains untested. A failure should include a reproducible
history in the model's vocabulary, the permitted outcomes, and what the program
actually did.

Model checking establishes properties of the model within the scope checked.
Replay checks the executions observed, not every possible program execution.
Independent tools such as Valgrind, AddressSanitizer, and UndefinedBehaviorSanitizer
can check for implementation faults outside the behavioral specification.
