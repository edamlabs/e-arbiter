"""providers/drivers/model/kv/kvcached/driver: a kvcached KV pool, read and capped inside its engine's container."""

from typing import TYPE_CHECKING, Self

import aiodocker
import msgspec

from earbiter.infra.errors import KvError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.models.providers.model import KvUsage
from earbiter.ports.providers.model import KvPort
from earbiter.providers.drivers.model.kv.kvcached.bank import ACCEPTED, PYTHON, UNLIMITED, KvcachedStatement
from earbiter.providers.drivers.model.kv.kvcached.wires import LimitWire, UsageWire

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from types import TracebackType

    from aiodocker.stream import Message, Stream


class KvcachedDriver(KvPort):
    """kvcached: each call is one `docker exec` of a banked statement in the engine's container, answered in JSON."""

    spec = ProviderSpec(name="kvcached", nature=Nature.DRIVER, capability="kv")

    def __init__(self) -> None:
        self._client: aiodocker.Docker | None = None

    ##### PRIVATE #####

    @property
    def _common_client(self) -> aiodocker.Docker:
        """The open Docker client; using the driver before `async with` is a bug of the caller."""
        match self._client:
            case None:
                msg = "KvcachedDriver used before it was opened"
                raise KvError(msg)
            case client:
                return client

    async def _common_exec[W](self, container: str, statement: KvcachedStatement, wire: type[W], *args: str) -> W:
        """One statement run in `container`; its last stdout line decoded as `wire`."""
        try:
            target = await self._common_client.containers.get(container)
            execution = await target.exec([PYTHON, "-c", statement, *args], stdout=True, stderr=True)
            stream = execution.start(detach=False)
            ### aiodocker types Stream.__aexit__'s arguments as never None: entered and closed by hand.
            await stream.__aenter__()
            try:
                chunks = [message.data async for message in self._common_read(stream) if message.stream == 1]
            finally:
                await stream.close()
            return msgspec.json.decode(b"".join(chunks).strip().splitlines()[-1], type=wire)
        except (aiodocker.DockerError, msgspec.DecodeError, IndexError) as error:
            msg = f"{container}: {error}"
            raise KvError(msg) from error

    @staticmethod
    async def _common_read(stream: Stream) -> AsyncIterator[Message]:
        """The exec's output messages until it closes."""
        while (message := await stream.read_out()) is not None:
            yield message

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Opens the Docker client the statements run through."""
        self._client = aiodocker.Docker()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Closes the Docker client."""
        await self._common_client.close()
        self._client = None

    async def health(self) -> bool:
        """Whether the Docker daemon the statements run through answers."""
        try:
            await self._common_client.version()
        except aiodocker.DockerError:
            return False
        return True

    async def usage(self, container: str, instance: str) -> KvUsage:
        """The pool `instance` of the engine in `container`: its charge and its limit (None when uncapped)."""
        answer = await self._common_exec(container, KvcachedStatement.USAGE, UsageWire, instance)
        return KvUsage(charged=answer.charged, limit=None if answer.limit >= UNLIMITED else answer.limit)

    async def limit(self, container: str, instance: str, limit: int) -> None:
        """Caps the pool `instance` of the engine in `container` at `limit` bytes; refused unless kvcached accepts."""
        answer = await self._common_exec(container, KvcachedStatement.LIMIT, LimitWire, instance, str(limit))
        match answer.status:
            case status if status == ACCEPTED:
                return
            case status:
                msg = f"{container}: limit {limit} not accepted: {status}"
                raise KvError(msg)
