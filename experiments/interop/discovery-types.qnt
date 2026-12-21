module discovery_types {
  type Item = { name: str, amount: int }
  type Option[a] = Present(a) | Absent
  type Input = Update({ items: List[Item], labels: Set[str], lookup: str -> int }) | Inspect
  type Output = Option[(bool, Item)]
  type State = { total: int, history: List[Input] }
  var state: State
  pure def identity(x) = x
  pure def classify(input: Input): Output = match input {
    | Update(data) => Present((true, { name: "updated", amount: data.items.length() }))
    | Inspect => Absent
  }
  action init = state' = { total: 0, history: List() }
}
