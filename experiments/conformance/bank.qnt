// Executable bank payment-batch contract, independent of the Python program.
module bank {
  type Input = { op: str, source: str, target: str, amount: int }
  type Result = { ok: bool, code: str }
  type Entry = { key: str, value: int }
  type Store = { published: List[Entry], staged: List[Entry], active: bool }
  type State = { app: { rejections: int }, store: Store }
  type Outcome = { state: State, result: Result }
  type Protocol = Call(Input) | Return(Result)

  pure val initial: State = {
    app: { rejections: 0 },
    store: { published: [
      { key: "alice", value: 100 }, { key: "bob", value: 0 }
    ], staged: [], active: false }
  }
  pure def answer(s: State, ok: bool, code: str): Outcome =
    { state: s, result: { ok: ok, code: code } }

  pure def transition(s: State, req: Input): Outcome = {
    if (req.op == "begin") {
      if (s.store.active) answer(s, false, "already_active")
      else answer({ ...s, store: {
        ...s.store, staged: s.store.published, active: true
      } }, true, "begun")
    } else if (not(Set("pay", "commit").contains(req.op)))
      answer(s, false, "unknown_operation")
    else if (not(s.store.active)) answer(s, false, "no_batch")
    else if (req.op == "commit") answer({ ...s, store: {
      published: s.store.staged, staged: [], active: false
    } }, true, "committed")
    else if (req.op == "pay") {
      val sources = s.store.staged.select(e => e.key == req.source)
      val targets = s.store.staged.select(e => e.key == req.target)
      if (sources.length() == 0 or targets.length() == 0)
        answer(s, false, "unknown_account")
      else if (req.amount <= 0) answer(s, false, "invalid_amount")
      else if (sources.head().value < req.amount)
        answer({ ...s, app: { rejections: s.app.rejections + 1 } },
          false, "insufficient_funds")
      else answer({ ...s, store: { ...s.store,
        staged: s.store.staged.foldl([], (entries, e) => entries.append(
          if (req.source == req.target) e
          else if (e.key == req.source) { ...e, value: e.value - req.amount }
          else if (e.key == req.target) { ...e, value: e.value + req.amount }
          else e))
      } }, true, "staged")
    } else answer(s, false, "unknown_operation")
  }

  pure def accepts(before: State, call: Protocol, reply: Protocol, after: State): bool =
    match call {
      | Call(req) => match reply {
          | Return(res) => transition(before, req) == { state: after, result: res }
          | Call(_) => false
        }
      | Return(_) => false
    }

  pure val begin: Input = { op: "begin", source: "", target: "", amount: 0 }
  pure val stage: Input = { op: "pay", source: "alice", target: "bob", amount: 30 }
  pure val reject: Input = { op: "pay", source: "alice", target: "bob", amount: 200 }
  pure val commit: Input = { op: "commit", source: "", target: "", amount: 0 }
  pure val story: List[Input] = [begin, stage, reject, commit]
  pure val requestDomain = Set(begin, stage, reject, commit,
    { op: "pay", source: "bob", target: "alice", amount: 10 },
    { op: "pay", source: "missing", target: "bob", amount: 1 },
    { op: "pay", source: "alice", target: "bob", amount: 0 },
    { op: "pay", source: "alice", target: "alice", amount: 10 })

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
    state.store.published.foldl(0, (total, e) => total + e.value) == 100,
    state.store.staged.select(e => e.value < 0).length() == 0
  }
}
