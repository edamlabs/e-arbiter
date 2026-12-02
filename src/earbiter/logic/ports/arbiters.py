"""logic/ports/arbiters: what an arbiter is — a pure decision from one snapshot of the world to the actions it needs."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from earbiter.logic.arbiters.arbiter.models import Action, State


@runtime_checkable
class ArbiterPort(Protocol):
    """An arbiter: the actions that bring the world in `state` inside its devices, and nothing when it already is."""

    def run(self, state: State) -> tuple[Action, ...]:
        """The actions for one snapshot; empty when the world is where it should be."""
        ...
