"""providers/drivers/store/snapshot/file/driver: the last pass as one JSON file, replaced atomically."""

import asyncio
from typing import TYPE_CHECKING, Self

import msgspec

from earbiter.infra.errors import SnapshotError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.ports.providers.store import SnapshotPort
from earbiter.providers.drivers.store.snapshot.file.bank import SnapshotMode, SnapshotPath

if TYPE_CHECKING:
    from pathlib import Path
    from types import TracebackType

    from earbiter.models.providers.store import Snapshot


class FileSnapshotDriver(SnapshotPort):
    """A JSON file in the state directory: written beside, then renamed over the last, so a reader never sees half."""

    spec = ProviderSpec(name="file", nature=Nature.DRIVER, capability="snapshot")

    def __init__(self, root: Path) -> None:
        self._root = root
        self._encoder = msgspec.json.Encoder()

    ##### PRIVATE #####

    def _write_replace(self, body: bytes) -> None:
        """The body to the temporary file, readable by all, then renamed over the published one."""
        temp = self._root / SnapshotPath.TEMP
        temp.write_bytes(body)
        temp.chmod(SnapshotMode.FILE)
        temp.replace(self._root / SnapshotPath.STATE)

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Creates the state directory."""
        try:
            await asyncio.to_thread(self._root.mkdir, parents=True, exist_ok=True)
        except OSError as error:
            msg = f"{self._root}: {error}"
            raise SnapshotError(msg) from error
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Nothing is held between writes."""
        return

    async def health(self) -> bool:
        """Whether the state directory exists."""
        return self._root.is_dir()

    async def write(self, snapshot: Snapshot) -> None:
        """Publishes `snapshot`, replacing the last one."""
        try:
            await asyncio.to_thread(self._write_replace, self._encoder.encode(snapshot))
        except OSError as error:
            msg = f"{self._root / SnapshotPath.STATE}: {error}"
            raise SnapshotError(msg) from error
