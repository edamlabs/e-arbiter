"""ports/providers/compute: the compute capabilities — GPU memory as the driver sees it, the containers that hold it,
and the sessions that keep on-demand ones alive."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from earbiter.ports.providers.base import ProviderPort

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable

    from earbiter.models.providers.compute import Container, ContainerEvent, GpuMemory, GpuProcess


@runtime_checkable
class GpuPort(ProviderPort, Protocol):
    """GPU memory: every device's total and use, and every process holding it."""

    async def devices(self) -> tuple[GpuMemory, ...]:
        """Every GPU with its total and used bytes."""
        ...

    async def processes(self) -> tuple[GpuProcess, ...]:
        """Every process holding GPU memory, on every GPU."""
        ...


@runtime_checkable
class ContainerPort(ProviderPort, Protocol):
    """Containers: their labels and state, who owns a host PID, their lifecycle events, and start and stop."""

    ##### PUBLIC #####

    async def containers(self) -> tuple[Container, ...]:
        """Every container, running or not, with its labels."""
        ...

    async def owners(self, pids: Iterable[int]) -> dict[int, str]:
        """The id of the container each host PID runs in; a PID outside any container is absent."""
        ...

    def events(self) -> AsyncIterator[ContainerEvent]:
        """Container lifecycle events as they happen."""
        ...

    async def start(self, name: str) -> None:
        """Starts a container."""
        ...

    async def stop(self, name: str) -> None:
        """Stops a container."""
        ...


@runtime_checkable
class SessionPort(ProviderPort, Protocol):
    """Who keeps on-demand containers alive: each session's container and when it expires, renewed by use."""

    async def expiries(self) -> dict[str, float]:
        """Every live session: its container's name, and the unix time it expires at."""
        ...
