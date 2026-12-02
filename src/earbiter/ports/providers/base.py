"""ports/providers/base: what every provider is — a scoped resource that declares itself and answers its health."""

from typing import TYPE_CHECKING, Protocol, Self, runtime_checkable

if TYPE_CHECKING:
    from types import TracebackType

    from earbiter.models.providers.base import ProviderSpec


@runtime_checkable
class ProviderPort(Protocol):
    """A provider: opened by `async with`, closed on exit, declaring its spec and answering its health."""

    spec: ProviderSpec

    async def __aenter__(self) -> Self:
        """Opens the provider's resources."""
        ...

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Releases the provider's resources."""
        ...

    async def health(self) -> bool:
        """Whether the provider answers."""
        ...
