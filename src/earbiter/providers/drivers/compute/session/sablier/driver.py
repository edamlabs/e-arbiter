"""providers/drivers/compute/session/sablier/driver: Sablier's sessions, read from its Prometheus endpoint."""

from typing import TYPE_CHECKING, Self

import aiohttp
from prometheus_client.parser import text_string_to_metric_families

from earbiter.infra.errors import SessionError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.ports.providers.compute import SessionPort
from earbiter.providers.drivers.compute.session.sablier.bank import SablierMetric, SablierPath

if TYPE_CHECKING:
    from types import TracebackType


class SablierDriver(SessionPort):
    """Sablier: one gauge per live session carries the unix time it expires at, pushed back by every request."""

    spec = ProviderSpec(name="sablier", nature=Nature.DRIVER, capability="session")

    def __init__(self, url: str, timeout: float) -> None:
        self._url = url
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session: aiohttp.ClientSession | None = None

    ##### PRIVATE #####

    @property
    def _common_session(self) -> aiohttp.ClientSession:
        """The open session; using the driver before `async with` is a bug of the caller."""
        match self._session:
            case None:
                msg = "SablierDriver used before it was opened"
                raise SessionError(msg)
            case session:
                return session

    @staticmethod
    def _expiries_parse(text: str) -> dict[str, float]:
        """Each expiry gauge's instance and value."""
        return {
            sample.labels[SablierMetric.INSTANCE]: sample.value
            for family in text_string_to_metric_families(text)
            if family.name == SablierMetric.EXPIRES
            for sample in family.samples
        }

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
        """Whether Sablier answers its metrics."""
        try:
            await self.expiries()
        except SessionError:
            return False
        return True

    async def expiries(self) -> dict[str, float]:
        """Every live session: its container's name, and the unix time it expires at."""
        try:
            async with self._common_session.get(self._url + SablierPath.METRICS) as response:
                response.raise_for_status()
                return self._expiries_parse(await response.text())
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as error:
            msg = f"{self._url}{SablierPath.METRICS}: {error}"
            raise SessionError(msg) from error
