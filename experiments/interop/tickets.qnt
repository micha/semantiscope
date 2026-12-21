module tickets {
  type Mode = Issue({ title: str, weight: int }) | Cancel({ title: str, weight: int })
  type Request = { mode: Mode, audit: { labels: List[str] } }
  type DependencyRequest = { numbers: List[int], context: { call: int, label: str } }
  type DependencyReply = { value: int, ledger: { calls: int, total: int } }
  type Decision = Granted({ ticket: int, labels: List[str] }) | Refused({ reason: str })
  type Result = { decision: Decision, attempts: int, readings: List[int] }
  type Yield = Call(DependencyRequest) | Return(Result)

  var attempts: int
  var phase: int
  var labels: List[str]
  var readings: List[int]
  var out: Yield

  action init = all {
    attempts' = 0,
    phase' = 0,
    labels' = [],
    readings' = [],
    out' = Return({ decision: Refused({ reason: "init" }), attempts: 0, readings: [] }),
  }

  action start(request: Request): bool = {
    val title = match request.mode { Issue(v) => v.title | Cancel(v) => v.title }
    val weight = match request.mode { Issue(v) => v.weight | Cancel(v) => -v.weight }
    all {
      phase == 0,
      attempts' = attempts + 1,
      phase' = 1,
      labels' = request.audit.labels,
      readings' = [],
      out' = Call({ numbers: [weight], context: { call: attempts + 1, label: title } }),
    }
  }

  action resume(reply: DependencyReply): bool = all {
    phase > 0,
    attempts' = attempts,
    labels' = labels,
    readings' = readings.append(reply.value),
    phase' = if (phase == 1 and reply.value >= 0) 2 else 0,
    out' = if (phase == 1 and reply.value >= 0)
      Call({ numbers: [reply.value], context: { call: attempts, label: "confirm" } })
    else Return({
      decision: if (reply.value < 0) Refused({ reason: "negative native reading" })
        else Granted({ ticket: reply.value, labels: labels }),
      attempts: attempts,
      readings: readings.append(reply.value),
    }),
  }
}
