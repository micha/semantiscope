"""Production executor for synchronous local component calls.

The runtime knows only instance identities and bindings, not application names,
requests, results, or state fields. Observation is optional and separate from
execution. A rejected result is an ordinary value: there is no implicit rollback.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Generator, Mapping, Protocol


@dataclass(frozen=True)
class Call:
    """Call a bound dependency and resume with its returned result."""

    service: str
    request: Any


@dataclass(frozen=True)
class Return:
    """Complete the current synchronous request."""

    result: Any


Transition = Generator[Call | Return, Any, None]


class Component(Protocol):
    state: Any

    def transition(self, request: Any) -> Transition: ...


class ProtocolError(RuntimeError):
    pass


class Runtime:
    """Execute the same component entrypoints in production and during replay.

    Bindings map (caller instance, service name) to a provider instance. The
    acyclic, single-outer-request subset deliberately excludes callbacks and
    environmental effects. No state is copied by ``call``.
    """

    def __init__(
        self,
        components: Mapping[str, Component],
        bindings: Mapping[tuple[str, str], str],
    ) -> None:
        self.components = dict(components)
        self.bindings = dict(bindings)

    def call(self, instance: str, request: Any) -> Any:
        return self._invoke(instance, request, ())

    def _invoke(self, instance: str, request: Any, stack: tuple[str, ...]) -> Any:
        if instance in stack:
            raise ProtocolError(f"cyclic call: {' -> '.join((*stack, instance))}")
        if instance not in self.components:
            raise ProtocolError(f"unbound component instance: {instance}")
        continuation = self.components[instance].transition(request)
        try:
            event = next(continuation)
            while True:
                if isinstance(event, Call):
                    binding = (instance, event.service)
                    if binding not in self.bindings:
                        raise ProtocolError(f"unbound dependency: {binding!r}")
                    reply = self._invoke(
                        self.bindings[binding], event.request, (*stack, instance)
                    )
                    event = continuation.send(reply)
                elif isinstance(event, Return):
                    result = event.result
                    try:
                        next(continuation)
                    except StopIteration:
                        return result
                    raise ProtocolError(f"{instance} yielded after Return")
                else:
                    raise ProtocolError(f"{instance} yielded invalid boundary event")
        except StopIteration as error:
            raise ProtocolError(f"{instance} ended without Return") from error
        finally:
            continuation.close()

    def snapshot(self) -> dict[str, Any]:
        """Inspect retained state directly, without any domain-specific mapping."""
        return deepcopy(
            {instance: component.state for instance, component in self.components.items()}
        )
