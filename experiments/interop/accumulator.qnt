module accumulator {
  type Request = { numbers: List[int], meta: { label: str, reject: bool } }
  type DependencyRequest = { numbers: List[int], context: { call: int, label: str } }
  type DependencyReply = { value: int, ledger: { calls: int, total: int } }
  type Result = { accepted: bool, observed: int, state: { calls: int, total: int }, note: str }
  type Yield = Call(DependencyRequest) | Return(Result)

  var calls: int
  var total: int
  var pending: Request
  var waiting: bool
  var out: Yield

  action init = all {
    calls' = 0,
    total' = 0,
    pending' = { numbers: [], meta: { label: "", reject: false } },
    waiting' = false,
    out' = Return({ accepted: true, observed: 0, state: { calls: 0, total: 0 }, note: "init" }),
  }

  action start(request: Request): bool = all {
    not(waiting),
    calls' = calls + 1,
    total' = total,
    pending' = request,
    waiting' = true,
    out' = Call({ numbers: request.numbers, context: { call: calls + 1, label: request.meta.label } }),
  }

  action resume(reply: DependencyReply): bool = all {
    waiting,
    calls' = calls,
    total' = total + reply.value,
    pending' = pending,
    waiting' = false,
    out' = Return({
      accepted: not(pending.meta.reject),
      observed: reply.value,
      state: { calls: calls, total: total + reply.value },
      note: pending.meta.label,
    }),
  }

  val snapshot = { calls: calls, total: total, waiting: waiting }
}
