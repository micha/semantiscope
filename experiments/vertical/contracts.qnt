// Executable contracts for the integrated feasibility prototype.
// Boundary integer representation is restricted to JavaScript safe integers.
// Ref object IDs are 2 (B) and 3 (C); this is a deliberately bounded example.
module store {
  type Entry = { key: str, value: int }
  type State = { published: List[Entry], staged: List[Entry], active: bool }
  type Input = { op: str, key: str, value: int }
  type Result = { ok: bool, code: str, found: bool, value: int }
  type Outcome = { state: State, result: Result }

  pure val initial: State = {
    published: [{ key: "main", value: 2 }, { key: "alice", value: 100 }, { key: "bob", value: 0 }],
    staged: [], active: false
  }
  pure def initialAccepts(s: State): bool = s == initial
  pure def answer(s: State, ok: bool, code: str, found: bool, value: int): Outcome =
    { state: s, result: { ok: ok, code: code, found: found, value: value } }
  pure def transition(s: State, req: Input): Outcome = {
    if (req.op == "begin") {
      if (s.active) answer(s, false, "already_active", false, 0)
      else answer({ ...s, staged: s.published, active: true }, true, "begun", false, 0)
    } else if (req.op == "get") {
      val matches = s.staged.select(e => e.key == req.key)
      if (not(s.active)) answer(s, false, "inactive", false, 0)
      else if (matches.length() == 0) answer(s, false, "missing", false, 0)
      else answer(s, true, "found", true, matches.head().value)
    } else if (not(Set("put", "commit", "abort").contains(req.op)))
      answer(s, false, "unknown_operation", false, 0)
    else if (not(s.active)) answer(s, false, "inactive", false, 0)
    else if (req.op == "abort")
      answer({ ...s, staged: [], active: false }, true, "aborted", false, 0)
    else if (req.op == "commit")
      answer({ published: s.staged, staged: [], active: false }, true, "committed", false, 0)
    else {
      val matches = s.staged.select(e => e.key == req.key)
      if (matches.length() == 0) answer(s, false, "missing", false, 0)
      else answer({ ...s, staged: s.staged.foldl([], (entries, e) => entries.append(
        if (e.key == req.key) { ...e, value: req.value } else e))
      }, true, "written", true, req.value)
    }
  }
  pure def accepts(before: State, input: Input, result: Result, after: State): bool =
    transition(before, input) == { state: after, result: result }
  pure val story: List[Input] = [
    { op: "begin", key: "", value: 0 },
    { op: "put", key: "main", value: 3 },
    { op: "put", key: "missing", value: 3 },
    { op: "commit", key: "", value: 0 }
  ]
  pure val requestDomain = Set(
    { op: "begin", key: "", value: 0 },
    { op: "get", key: "main", value: 0 },
    { op: "get", key: "missing", value: 0 },
    { op: "put", key: "main", value: 3 },
    { op: "put", key: "main", value: 2 },
    { op: "put", key: "missing", value: 3 },
    { op: "commit", key: "", value: 0 },
    { op: "abort", key: "", value: 0 })
  var state: State
  var result: Result
  var event: Input
  var index: int
  action initialize(s: State): bool = all {
    state' = s,
    result' = { ok: false, code: "initial", found: false, value: 0 },
    event' = story[0], index' = 0
  }
  action init = initialize(initial)
  action execute(req: Input): bool = {
    val out = transition(state, req)
    all { state' = out.state, result' = out.result, event' = req, index' = index + 1 }
  }
  action step = { nondet req = requestDomain.oneOf() execute(req) }
  invariant safe = state.active or state.staged == []
}

module dml {
  import store
  type OwnState = { poisoned: bool }
  type State = { app: OwnState, store: store::State }
  type Input = { op: str, name: str, target: int }
  type Result = { ok: bool, code: str }
  type Outcome = { state: State, result: Result }
  pure val initial: State = {
    app: { poisoned: false },
    store: { published: [{ key: "main", value: 2 }], staged: [], active: false }
  }
  pure def initialAccepts(s: State): bool = s == initial
  pure def answer(s: State, ok: bool, code: str): Outcome =
    { state: s, result: { ok: ok, code: code } }
  pure def transition(s: State, req: Input): Outcome = {
    if (req.op == "begin") {
      val dep = store::transition(s.store, { op: "begin", key: "", value: 0 })
      if (dep.result.ok) answer({ app: { poisoned: false }, store: dep.state }, true, "begun")
      else answer(s, false, dep.result.code)
    } else if (not(Set("set_ref", "commit").contains(req.op)))
      answer(s, false, "unknown_operation")
    else if (not(s.store.active)) answer(s, false, "no_writer")
    else if (req.op == "commit") {
      if (s.app.poisoned) {
        val dep = store::transition(s.store, { op: "abort", key: "", value: 0 })
        answer({ app: { poisoned: false }, store: dep.state }, false, "poisoned")
      } else {
        val dep = store::transition(s.store, { op: "commit", key: "", value: 0 })
        answer({ ...s, store: dep.state }, dep.result.ok, dep.result.code)
      }
    } else if (s.app.poisoned) answer(s, false, "poisoned")
    else {
      val found = store::transition(s.store, { op: "get", key: req.name, value: 0 })
      if (not(found.result.found))
        answer({ app: { poisoned: true }, store: found.state }, false, "missing_ref")
      else if (not(Set(2, 3).contains(req.target)))
        answer({ app: { poisoned: true }, store: found.state }, false, "missing_object")
      else {
        val dep = store::transition(found.state, { op: "put", key: req.name, value: req.target })
        answer({ ...s, store: dep.state }, dep.result.ok, if (dep.result.ok) "staged" else dep.result.code)
      }
    }
  }
  pure def accepts(before: State, input: Input, result: Result, after: State): bool =
    transition(before, input) == { state: after, result: result }
  pure val story: List[Input] = [
    { op: "begin", name: "", target: 0 },
    { op: "set_ref", name: "main", target: 3 },
    { op: "set_ref", name: "missing", target: 3 },
    { op: "commit", name: "", target: 0 }
  ]
  pure val requestDomain = Set(
    { op: "begin", name: "", target: 0 },
    { op: "set_ref", name: "main", target: 3 },
    { op: "set_ref", name: "main", target: 2 },
    { op: "set_ref", name: "main", target: 9 },
    { op: "set_ref", name: "missing", target: 3 },
    { op: "commit", name: "", target: 0 })
  var state: State
  var result: Result
  var event: Input
  var index: int
  action init = all {
    state' = initial, result' = { ok: false, code: "initial" }, event' = story[0], index' = 0
  }
  action execute(req: Input): bool = {
    val out = transition(state, req)
    all { state' = out.state, result' = out.result, event' = req, index' = index + 1 }
  }
  action step = { nondet req = requestDomain.oneOf() execute(req) }
  invariant safe = and { state.store.active or state.store.staged == [], state.app.poisoned implies state.store.active }
}

module bank {
  import store
  type OwnState = { rejections: int }
  type State = { app: OwnState, store: store::State }
  type Input = { op: str, source: str, target: str, amount: int }
  type Result = { ok: bool, code: str }
  type Outcome = { state: State, result: Result }
  pure val initial: State = {
    app: { rejections: 0 },
    store: { published: [{ key: "alice", value: 100 }, { key: "bob", value: 0 }], staged: [], active: false }
  }
  pure def initialAccepts(s: State): bool = s == initial
  pure def answer(s: State, ok: bool, code: str): Outcome =
    { state: s, result: { ok: ok, code: code } }
  pure def transition(s: State, req: Input): Outcome = {
    if (req.op == "begin") {
      val dep = store::transition(s.store, { op: "begin", key: "", value: 0 })
      answer({ ...s, store: dep.state }, dep.result.ok, dep.result.code)
    } else if (not(Set("pay", "commit").contains(req.op)))
      answer(s, false, "unknown_operation")
    else if (not(s.store.active)) answer(s, false, "no_batch")
    else if (req.op == "commit") {
      val dep = store::transition(s.store, { op: "commit", key: "", value: 0 })
      answer({ ...s, store: dep.state }, dep.result.ok, dep.result.code)
    } else {
      val source = store::transition(s.store, { op: "get", key: req.source, value: 0 })
      val target = store::transition(source.state, { op: "get", key: req.target, value: 0 })
      if (not(source.result.found) or not(target.result.found)) answer(s, false, "unknown_account")
      else if (req.amount <= 0) answer(s, false, "invalid_amount")
      else if (source.result.value < req.amount)
        answer({ ...s, app: { rejections: s.app.rejections + 1 } }, false, "insufficient_funds")
      else if (req.source == req.target) answer(s, true, "staged")
      else {
        val debit = store::transition(target.state, { op: "put", key: req.source, value: source.result.value - req.amount })
        val credit = store::transition(debit.state, { op: "put", key: req.target, value: target.result.value + req.amount })
        answer({ ...s, store: credit.state }, true, "staged")
      }
    }
  }
  pure def accepts(before: State, input: Input, result: Result, after: State): bool =
    transition(before, input) == { state: after, result: result }
  pure val story: List[Input] = [
    { op: "begin", source: "", target: "", amount: 0 },
    { op: "pay", source: "alice", target: "bob", amount: 30 },
    { op: "pay", source: "alice", target: "bob", amount: 200 },
    { op: "commit", source: "", target: "", amount: 0 }
  ]
  pure val requestDomain = Set(
    { op: "begin", source: "", target: "", amount: 0 },
    { op: "commit", source: "", target: "", amount: 0 },
    { op: "pay", source: "alice", target: "bob", amount: 30 },
    { op: "pay", source: "alice", target: "bob", amount: 200 },
    { op: "pay", source: "bob", target: "alice", amount: 10 },
    { op: "pay", source: "alice", target: "alice", amount: 10 },
    { op: "pay", source: "missing", target: "bob", amount: 1 },
    { op: "pay", source: "alice", target: "bob", amount: 0 })
  var state: State
  var result: Result
  var event: Input
  var index: int
  action init = all {
    state' = initial, result' = { ok: false, code: "initial" }, event' = story[0], index' = 0
  }
  action execute(req: Input): bool = {
    val out = transition(state, req)
    all { state' = out.state, result' = out.result, event' = req, index' = index + 1 }
  }
  action step = { nondet req = requestDomain.oneOf() execute(req) }
  invariant safe = and {
    state.store.active or state.store.staged == [],
    state.store.staged.select(e => e.value < 0).length() == 0,
    state.store.published.select(e => Set("alice", "bob").contains(e.key)).foldl(0, (n, e) => n + e.value) == 100
  }
}
