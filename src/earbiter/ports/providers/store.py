"""ports/providers/store: where the arbiter keeps what outlives one process — who leads, what was asked for, and the last
pass for whoever watches."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from earbiter.ports.providers.base import ProviderPort

if TYPE_CHECKING:
    from earbiter.models.providers.store import Snapshot


@runtime_checkable
class IntentPort(ProviderPort, Protocol):
    """One leader writes the GPU; any process asks it for a tenant to start, and the ask expires if nobody takes it."""

    ##### PUBLIC #####

    async def lead(self) -> bool:
        """Takes the lead for this provider's life; False when another process holds it."""
        ...

    async def led(self) -> bool:
        """Whether some process holds the lead now."""
        ...

    async def ask(self, name: str) -> None:
        """Asks the leader to start the tenant `name`."""
        ...

    async def drop(self, name: str) -> None:
        """Withdraws the ask for `name`."""
        ...

    async def pending(self, ttl: float) -> frozenset[str]:
        """Every tenant asked for in the last `ttl` seconds; older asks are dropped."""
        ...


@runtime_checkable
class SnapshotPort(ProviderPort, Protocol):
    """Where each pass is published for a watcher; replaced whole, never read half-written."""

    async def write(self, snapshot: Snapshot) -> None:
        """Publishes `snapshot`, replacing the last one."""
        ...
