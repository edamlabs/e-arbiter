"""providers/drivers/store/intent/file/driver: the lead as an advisory file lock, each ask as one file in a folder."""

import asyncio
import fcntl
import os
import time
from typing import TYPE_CHECKING, Self

from earbiter.infra.errors import IntentError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.ports.providers.store import IntentPort
from earbiter.providers.drivers.store.intent.file.bank import IntentPath

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
    from types import TracebackType


class FileDriver(IntentPort):
    """A directory every arbiter process of the host sees: `flock` on the lead file elects the one writer (the kernel
    frees it when its process dies), and an ask is a file named for its tenant, aged by its mtime."""

    spec = ProviderSpec(name="file", nature=Nature.DRIVER, capability="intent")

    def __init__(self, root: Path) -> None:
        self._root = root
        self._lead: int | None = None

    ##### PRIVATE #####

    def _lead_take(self) -> bool:
        """The exclusive lock, without waiting; the descriptor stays open for as long as the lead is held."""
        fd = os.open(self._root / IntentPath.LEAD, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return False
        self._lead = fd
        return True

    def _led_probe(self) -> bool:
        """Whether a shared lock is refused: then an exclusive one is held elsewhere."""
        fd = os.open(self._root / IntentPath.LEAD, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        finally:
            os.close(fd)
        return False

    def _pending_read(self, ttl: float) -> frozenset[str]:
        """The asks younger than `ttl`; the older ones are unlinked."""
        now = time.time()
        asks = list((self._root / IntentPath.ASKS).iterdir())
        stale = [a for a in asks if now - a.stat().st_mtime > ttl]
        [a.unlink(missing_ok=True) for a in stale]
        return frozenset(a.name for a in asks if a not in stale)

    async def _common_io[T](self, work: Callable[[], T]) -> T:
        """A filesystem call off the loop, its failure translated at the border."""
        try:
            return await asyncio.to_thread(work)
        except OSError as error:
            msg = f"{self._root}: {error}"
            raise IntentError(msg) from error

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Creates the state directory and its folder of asks."""
        await self._common_io(lambda: (self._root / IntentPath.ASKS).mkdir(parents=True, exist_ok=True))
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Releases the lead, when held."""
        match self._lead:
            case None:
                return
            case fd:
                self._lead = None
                await self._common_io(lambda: os.close(fd))

    async def health(self) -> bool:
        """Whether the folder of asks exists."""
        return (self._root / IntentPath.ASKS).is_dir()

    async def lead(self) -> bool:
        """Takes the lead for this provider's life; False when another process holds it."""
        return self._lead is not None or await self._common_io(self._lead_take)

    async def led(self) -> bool:
        """Whether some process holds the lead now."""
        return self._lead is not None or await self._common_io(self._led_probe)

    async def ask(self, name: str) -> None:
        """Asks the leader to start the tenant `name`."""
        await self._common_io((self._root / IntentPath.ASKS / name).touch)

    async def drop(self, name: str) -> None:
        """Withdraws the ask for `name`."""
        await self._common_io(lambda: (self._root / IntentPath.ASKS / name).unlink(missing_ok=True))

    async def pending(self, ttl: float) -> frozenset[str]:
        """Every tenant asked for in the last `ttl` seconds; older asks are dropped."""
        return await self._common_io(lambda: self._pending_read(ttl))
