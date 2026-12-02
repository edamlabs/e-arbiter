"""ports/providers/model: the model-serving capabilities — an engine that sleeps and wakes, and an elastic KV pool."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from earbiter.ports.providers.base import ProviderPort

if TYPE_CHECKING:
    from earbiter.models.providers.model import KvUsage


@runtime_checkable
class ServePort(ProviderPort, Protocol):
    """A model server that gives its memory back by sleeping and takes it again by waking."""

    ##### PUBLIC #####

    async def sleeping(self, url: str) -> bool:
        """Whether the server at `url` sleeps."""
        ...

    async def sleep(self, url: str) -> None:
        """Puts the server at `url` to sleep: weights to host memory, KV dropped."""
        ...

    async def wake(self, url: str) -> None:
        """Wakes the server at `url`."""
        ...


@runtime_checkable
class KvPort(ProviderPort, Protocol):
    """An elastic KV pool a container's engine holds: what it charges, and the cap it may grow to."""

    async def usage(self, container: str, instance: str) -> KvUsage:
        """The pool `instance` of the engine in `container`: its charge and its limit."""
        ...

    async def limit(self, container: str, instance: str, limit: int) -> None:
        """Caps the pool `instance` of the engine in `container` at `limit` bytes."""
        ...
