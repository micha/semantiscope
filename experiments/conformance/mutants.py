"""Deliberately incorrect demo programs, never imported on the normal path.

Only application implementations are altered. They still use the real storage
service through ordinary Calls; no mutation is made in the validator or its
observation path. This module contains no expected-state or verdict logic.
"""

from typing import Any

from apps import BankBatch, RefWriter, outcome
from boundary import Call, Return, Transition


class MutantRefWriter(RefWriter):
    def __init__(self, fault: str) -> None:
        super().__init__()
        self.fault = fault  # Immutable implementation selection, not logical state.

    def _reject_missing(self) -> Transition:
        self.state["poisoned"] = self.fault != "poison"
        if self.fault == "wrong_state":
            yield Call("store", {"op": "write", "key": "main", "value": "B"})
        elif self.fault == "lost_staged":
            yield Call("store", {"op": "abort"})
            yield Call("store", {"op": "begin"})
        if self.fault == "wrong_result":
            yield Return(outcome(True, "staged"))
        else:
            yield Return(outcome(False, "missing_ref"))

    def _stage_ref(self, request: dict[str, Any]) -> Transition:
        if self.fault == "erroneous_rejection":
            yield Return(outcome(False, "spurious_rejection"))
        else:
            yield from super()._stage_ref(request)


class MutantBankBatch(BankBatch):
    def __init__(self, fault: str) -> None:
        super().__init__()
        self.fault = fault

    def _reject_overdraft(self) -> Transition:
        self.state["rejections"] += 1
        if self.fault == "wrong_state":
            previous = yield Call("store", {"op": "read", "key": "alice"})
            yield Call(
                "store",
                {"op": "write", "key": "alice", "value": previous["value"] + 1},
            )
        elif self.fault == "lost_staged":
            yield Call("store", {"op": "abort"})
            yield Call("store", {"op": "begin"})
        elif self.fault == "poison":
            # Erroneous implicit rollback on rejection closes the usable batch.
            yield Call("store", {"op": "abort"})
        if self.fault == "wrong_result":
            yield Return(outcome(True, "staged"))
        else:
            yield Return(outcome(False, "insufficient_funds"))

    def _stage_payment(
        self, request: dict[str, Any], source: dict[str, Any], target: dict[str, Any]
    ) -> Transition:
        if self.fault == "erroneous_rejection":
            yield Return(outcome(False, "spurious_rejection"))
        else:
            yield from super()._stage_payment(request, source, target)


def create_mutant(application: str, fault: str) -> RefWriter | BankBatch:
    if application == "dml":
        return MutantRefWriter(fault)
    if application == "bank":
        return MutantBankBatch(fault)
    raise ValueError(f"unknown mutant application: {application}")
