// Spike conventions: each module exports exactly State, Input, and Result.
// These names are roles, not a separate mapping file. Native int is bounded to
// signed 64 bits in this spike; the Quint mathematical type remains unbounded.
module Store {
  type State = { value: int }
  type Input = { delta: int }
  type Result = { value: int }

  pure def apply(s: State, input: Input): (State, Result) = {
    val updated = s.value + input.delta
    ({ value: updated }, { value: updated })
  }
  pure val storeTest = apply({ value: 4 }, { delta: 3 }) == ({ value: 7 }, { value: 7 })
}

module Client {
  type State = { calls: int }
  type Input = { delta: int, reject: bool }
  type Result = { value: int, accepted: bool }

  // A provider's earlier changes survive this consumer's later rejection.
  // This is a pure specification helper, not an implemented evaluator bridge.
  pure def finish(s: State, input: Input, providerValue: int): (State, Result) =
    ({ calls: s.calls + 1 }, { value: providerValue, accepted: not(input.reject) })
  pure val rejectedTest = finish({ calls: 0 }, { delta: 9, reject: true }, 9) ==
    ({ calls: 1 }, { value: 9, accepted: false })
}

// Typed yield/resume *shape* only; another team tests a real evaluator bridge.
module Protocol {
  import Store
  type Step = Call(Store::Input) | Return(Store::Result)
}

// An unrelated shape exercises the same generator and generic observer unchanged.
module Sensor {
  type Reading = { label: str, enabled: bool }
  type State = { current: Reading, samples: List[int] }
  type Input = { enable: bool }
  type Result = { enabled: bool }

  pure def apply(s: State, input: Input): (State, Result) =
    ({ current: { label: s.current.label, enabled: input.enable }, samples: s.samples },
     { enabled: input.enable })
  pure val sensorTest = apply(
    { current: { label: "temperature", enabled: true }, samples: List(1, 2) },
    { enable: false }) ==
    ({ current: { label: "temperature", enabled: false }, samples: List(1, 2) },
     { enabled: false })
}
