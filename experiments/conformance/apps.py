"""Independent applications using one real transactional-store implementation.

There are no imports from Quint contracts, replay code, or expected-state code.
The lists in each component's ``state`` are authoritative logical maps: store
reads and writes operate on those very lists. Nothing is reconstructed solely
for validation. ``create_program(...).call(request)`` is the production path.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from boundary import Call, Return, Runtime, Transition


FAULTS = (
    "none", "wrong_result", "wrong_state", "lost_staged", "poison", "erroneous_rejection"
)


def outcome(ok: bool, code: str) -> dict[str, Any]:
    return {"ok": ok, "code": code}


class TransactionalStore:
    """A single writer over an ordered finite string-keyed logical map."""

    def __init__(self, initial: list[dict[str, Any]]) -> None:
        if len({entry["key"] for entry in initial}) != len(initial):
            raise ValueError("duplicate store key")
        self.state = {"published": deepcopy(initial), "staged": [], "active": False}

    def transition(self, request: dict[str, Any]) -> Transition:
        op = request["op"]
        if op == "begin":
            if self.state["active"]:
                yield Return(outcome(False, "already_active"))
                return
            self.state["staged"] = deepcopy(self.state["published"])
            self.state["active"] = True
            yield Return(outcome(True, "begun"))
            return
        if not self.state["active"]:
            yield Return(outcome(False, "inactive"))
            return
        if op == "read":
            for entry in self.state["staged"]:
                if entry["key"] == request["key"]:
                    yield Return({"ok": True, "code": "found", "value": entry["value"]})
                    return
            yield Return(outcome(False, "missing"))
            return
        if op == "write":
            for entry in self.state["staged"]:
                if entry["key"] == request["key"]:
                    entry["value"] = request["value"]
                    yield Return(outcome(True, "written"))
                    return
            self.state["staged"].append(
                {"key": request["key"], "value": request["value"]}
            )
            yield Return(outcome(True, "written"))
            return
        if op == "commit":
            self.state["published"] = deepcopy(self.state["staged"])
            self.state["staged"] = []
            self.state["active"] = False
            yield Return(outcome(True, "committed"))
            return
        if op == "abort":
            self.state["staged"] = []
            self.state["active"] = False
            yield Return(outcome(True, "aborted"))
            return
        raise ValueError(f"unknown storage request: {op}")


class RefWriter:
    """Ref moves poison an open writer when a named ref is missing."""

    def __init__(self) -> None:
        self.state = {"poisoned": False}

    def _reject_missing(self) -> Transition:
        self.state["poisoned"] = True
        yield Return(outcome(False, "missing_ref"))

    def _stage_ref(self, request: dict[str, Any]) -> Transition:
        yield Call(
            "store",
            {"op": "write", "key": request["name"], "value": request["target"]},
        )
        yield Return(outcome(True, "staged"))

    def transition(self, request: dict[str, Any]) -> Transition:
        op = request["op"]
        if op == "begin":
            reply = yield Call("store", {"op": "begin"})
            if reply["ok"]:
                self.state["poisoned"] = False
            yield Return(reply)
            return
        if op == "set_ref":
            if self.state["poisoned"]:
                yield Return(outcome(False, "poisoned"))
                return
            reply = yield Call("store", {"op": "read", "key": request["name"]})
            if reply["code"] == "inactive":
                yield Return(outcome(False, "no_writer"))
                return
            if reply["code"] == "missing":
                yield from self._reject_missing()
                return
            if request["target"] not in ("B", "C"):
                self.state["poisoned"] = True
                yield Return(outcome(False, "missing_object"))
                return
            yield from self._stage_ref(request)
            return
        if op == "commit":
            if self.state["poisoned"]:
                yield Call("store", {"op": "abort"})
                self.state["poisoned"] = False
                yield Return(outcome(False, "poisoned"))
                return
            reply = yield Call("store", {"op": "commit"})
            if not reply["ok"]:
                yield Return(outcome(False, "no_writer"))
                return
            yield Return(outcome(True, "committed"))
            return
        yield Return(outcome(False, "unknown_operation"))


class BankBatch:
    """A rejected payment records rejection but preserves the open batch."""

    def __init__(self) -> None:
        self.state = {"rejections": 0}

    def _reject_overdraft(self) -> Transition:
        self.state["rejections"] += 1
        yield Return(outcome(False, "insufficient_funds"))

    def _stage_payment(
        self, request: dict[str, Any], source: dict[str, Any], target: dict[str, Any]
    ) -> Transition:
        if request["source"] != request["target"]:
            yield Call(
                "store",
                {
                    "op": "write",
                    "key": request["source"],
                    "value": source["value"] - request["amount"],
                },
            )
            yield Call(
                "store",
                {
                    "op": "write",
                    "key": request["target"],
                    "value": target["value"] + request["amount"],
                },
            )
        yield Return(outcome(True, "staged"))

    def transition(self, request: dict[str, Any]) -> Transition:
        op = request["op"]
        if op == "begin":
            reply = yield Call("store", {"op": "begin"})
            yield Return(reply)
            return
        if op == "pay":
            source = yield Call("store", {"op": "read", "key": request["source"]})
            if source["code"] == "inactive":
                yield Return(outcome(False, "no_batch"))
                return
            if not source["ok"]:
                yield Return(outcome(False, "unknown_account"))
                return
            target = yield Call("store", {"op": "read", "key": request["target"]})
            if not target["ok"]:
                yield Return(outcome(False, "unknown_account"))
                return
            amount = request["amount"]
            if amount <= 0:
                yield Return(outcome(False, "invalid_amount"))
                return
            if source["value"] < amount:
                yield from self._reject_overdraft()
                return
            yield from self._stage_payment(request, source, target)
            return
        if op == "commit":
            reply = yield Call("store", {"op": "commit"})
            if not reply["ok"]:
                yield Return(outcome(False, "no_batch"))
                return
            yield Return(outcome(True, "committed"))
            return
        yield Return(outcome(False, "unknown_operation"))


class Program:
    """A root component plus bound dependency, not a model-state adapter."""

    def __init__(self, app: RefWriter | BankBatch, store: TransactionalStore) -> None:
        self.runtime = Runtime({"app": app, "store": store}, {("app", "store"): "store"})

    def call(self, request: dict[str, Any]) -> Any:
        return self.runtime.call("app", request)

    def snapshot(self) -> dict[str, Any]:
        return self.runtime.snapshot()


def create_program(application: str, fault: str = "none") -> Program:
    if fault not in FAULTS:
        raise ValueError(f"unknown implementation variant: {fault}")
    if application == "dml":
        app = RefWriter()
        store = TransactionalStore([{"key": "main", "value": "B"}])
    elif application == "bank":
        app = BankBatch()
        store = TransactionalStore(
            [{"key": "alice", "value": 100}, {"key": "bob", "value": 0}]
        )
    else:
        raise ValueError(f"unknown application: {application}")
    if fault != "none":
        # Mutants are not imported or executed by the normal production program.
        from mutants import create_mutant

        app = create_mutant(application, fault)
    return Program(app, store)


def dml_program(fault: str = "none") -> Program:
    """Normal DML composition factory, loadable without validator domain logic."""
    return create_program("dml", fault)


def bank_program(fault: str = "none") -> Program:
    """Normal bank composition factory, using the same bound store component."""
    return create_program("bank", fault)
