// Executable DML ref-writer contract. No Python code is imported or consulted.
module dml {
  type Input = { op: str, name: str, target: str }
  type Result = { ok: bool, code: str }
  type Entry = { key: str, value: str }
  type Store = { published: List[Entry], staged: List[Entry], active: bool }
  type State = { app: { poisoned: bool }, store: Store }
  type Outcome = { state: State, result: Result }
  type Protocol = Call(Input) | Return(Result)

  pure val initial: State = {
    app: { poisoned: false },
    store: { published: [{ key: "main", value: "B" }], staged: [], active: false }
  }
  pure def answer(s: State, ok: bool, code: str): Outcome =
    { state: s, result: { ok: ok, code: code } }

  pure def transition(s: State, req: Input): Outcome = {
    if (req.op == "begin") {
      if (s.store.active) answer(s, false, "already_active")
      else answer({ ...s,
        app: { poisoned: false },
        store: { ...s.store, staged: s.store.published, active: true }
      }, true, "begun")
    } else if (not(Set("set_ref", "commit").contains(req.op)))
      answer(s, false, "unknown_operation")
    else if (not(s.store.active)) answer(s, false, "no_writer")
    else if (req.op == "commit") {
      if (s.app.poisoned) answer({
        app: { poisoned: false },
        store: { ...s.store, staged: [], active: false }
      }, false, "poisoned")
      else answer({ ...s, store: {
        published: s.store.staged, staged: [], active: false
      } }, true, "committed")
    } else if (req.op == "set_ref") {
      if (s.app.poisoned) answer(s, false, "poisoned")
      else if (s.store.staged.select(e => e.key == req.name).length() == 0)
        answer({ ...s, app: { poisoned: true } }, false, "missing_ref")
      else if (not(Set("B", "C").contains(req.target)))
        answer({ ...s, app: { poisoned: true } }, false, "missing_object")
      else answer({ ...s, store: { ...s.store,
        staged: s.store.staged.foldl([], (entries, e) => entries.append(
          if (e.key == req.name) { ...e, value: req.target } else e))
      } }, true, "staged")
    } else answer(s, false, "unknown_operation")
  }

  // This predicate, not a Python expected-state implementation, gives every verdict.
  pure def accepts(before: State, call: Protocol, reply: Protocol, after: State): bool =
    match call {
      | Call(req) => match reply {
          | Return(res) => transition(before, req) == { state: after, result: res }
          | Call(_) => false
        }
      | Return(_) => false
    }

  pure val begin: Input = { op: "begin", name: "", target: "" }
  pure val stage: Input = { op: "set_ref", name: "main", target: "C" }
  pure val reject: Input = { op: "set_ref", name: "missing", target: "C" }
  pure val commit: Input = { op: "commit", name: "", target: "" }
  pure val story: List[Input] = [begin, stage, reject, commit]
  pure val requestDomain = Set(begin, stage, reject, commit,
    { op: "set_ref", name: "main", target: "B" },
    { op: "set_ref", name: "main", target: "unknown" })

  var state: State
  var event: Protocol
  var reply: Protocol
  var index: int
  action init = all {
    state' = initial,
    event' = Call(begin),
    reply' = Return({ ok: false, code: "initial" }),
    index' = 0
  }
  action take(req: Input): bool = {
    val out = transition(state, req)
    all {
      state' = out.state,
      event' = Call(req),
      reply' = Return(out.result),
      index' = index + 1
    }
  }
  action step = {
    nondet req = requestDomain.oneOf()
    take(req)
  }
  action storyStep = all {
    index < story.length(),
    take(story[index])
  }
  invariant safe = and {
    state.store.active or state.store.staged == [],
    state.app.poisoned implies state.store.active
  }
}
