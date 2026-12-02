"""providers/drivers/model/serve/vllm/driver: a vLLM server's sleep mode over HTTP."""

from typing import TYPE_CHECKING, Self

import aiohttp

from earbiter.infra.errors import ServeError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.ports.providers.model import ServePort
from earbiter.providers.drivers.model.serve.vllm.bank import VllmPath

if TYPE_CHECKING:
    from types import TracebackType


class VllmDriver(ServePort):
    """vLLM: one HTTP session for every server the arbiter drives; a sleep or a wake waits for the server to finish it."""

    spec = ProviderSpec(name="vllm", nature=Nature.DRIVER, capability="serve")

    def __init__(self, timeout: float) -> None:
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session: aiohttp.ClientSession | None = None

    ##### PRIVATE #####

    @property
    def _common_session(self) -> aiohttp.ClientSession:
        """The open session; using the driver before `async with` is a bug of the caller."""
        match self._session:
            case None:
                msg = "VllmDriver used before it was opened"
                raise ServeError(msg)
            case session:
                return session

    async def _common_post(self, url: str, path: VllmPath) -> None:
        """One POST to a sleep-mode endpoint, its failure translated at the border."""
        try:
            async with self._common_session.post(url + path) as response:
                response.raise_for_status()
        except aiohttp.ClientError as error:
            msg = f"{url}{path}: {error}"
            raise ServeError(msg) from error

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Opens the HTTP session."""
        self._session = aiohttp.ClientSession(timeout=self._timeout)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Closes the HTTP session."""
        await self._common_session.close()
        self._session = None

    async def health(self) -> bool:
        """Whether the session is open: each server answers for itself through `sleeping`."""
        return self._session is not None and not self._session.closed

    async def sleeping(self, url: str) -> bool:
        """Whether the server at `url` sleeps."""
        try:
            async with self._common_session.get(url + VllmPath.IS_SLEEPING) as response:
                response.raise_for_status()
                return bool((await response.json())["is_sleeping"])
        except (aiohttp.ClientError, KeyError, ValueError) as error:
            msg = f"{url}{VllmPath.IS_SLEEPING}: {error}"
            raise ServeError(msg) from error

    async def sleep(self, url: str) -> None:
        """Puts the server at `url` to sleep: weights to host memory, KV dropped."""
        await self._common_post(url, VllmPath.SLEEP)

    async def wake(self, url: str) -> None:
        """Wakes the server at `url`."""
        await self._common_post(url, VllmPath.WAKE)
