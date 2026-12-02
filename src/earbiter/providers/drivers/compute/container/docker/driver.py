"""providers/drivers/compute/container/docker/driver: containers through the Docker Engine API, async."""

import asyncio
from pathlib import Path
from types import MappingProxyType, TracebackType
from typing import TYPE_CHECKING, Self

import aiodocker

from earbiter.infra.errors import ContainerError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.models.providers.compute import Container, ContainerEvent
from earbiter.ports.providers.compute import ContainerPort
from earbiter.providers.drivers.compute.container.docker.bank import CONTAINER_ID, DockerEvent, ProcPath

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable


class DockerDriver(ContainerPort):
    """Docker: one client for the driver's life; a PID is mapped to its container through its cgroup."""

    spec = ProviderSpec(name="docker", nature=Nature.DRIVER, capability="container")

    def __init__(self) -> None:
        self._client: aiodocker.Docker | None = None

    ##### PRIVATE #####

    @property
    def _common_client(self) -> aiodocker.Docker:
        """The open client; using the driver before `async with` is a bug of the caller."""
        match self._client:
            case None:
                msg = "DockerDriver used before it was opened"
                raise ContainerError(msg)
            case client:
                return client

    @staticmethod
    def _owners_read(pid: int) -> str | None:
        """The container id in a PID's cgroup; None when it runs in none, or is gone."""
        try:
            text = Path(ProcPath.CGROUP.format(pid=pid)).read_text()
        except OSError:
            return None
        return match[1] if (match := CONTAINER_ID.search(text)) else None

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Opens the Docker client."""
        self._client = aiodocker.Docker()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Closes the Docker client."""
        await self._common_client.close()
        self._client = None

    async def health(self) -> bool:
        """Whether the Docker daemon answers its version."""
        try:
            await self._common_client.version()
        except aiodocker.DockerError:
            return False
        return True

    async def containers(self) -> tuple[Container, ...]:
        """Every container, running or not, with its labels."""
        try:
            listed = await self._common_client.containers.list(all=True)
        except aiodocker.DockerError as error:
            raise ContainerError(str(error)) from error
        return tuple(
            Container(
                name=c["Names"][0].lstrip("/"),
                id=c["Id"],
                running=c["State"] == "running",
                labels=MappingProxyType(dict(c["Labels"] or {})),
            )
            for c in listed
        )

    async def owners(self, pids: Iterable[int]) -> dict[int, str]:
        """The id of the container each host PID runs in; a PID outside any container is absent."""
        pids = tuple(pids)
        found = await asyncio.gather(*(asyncio.to_thread(self._owners_read, pid) for pid in pids))
        return {pid: owner for pid, owner in zip(pids, found, strict=True) if owner is not None}

    async def events(self) -> AsyncIterator[ContainerEvent]:
        """Container start and die events as they happen."""
        subscriber = self._common_client.events.subscribe(filters={"type": [DockerEvent.TYPE]})
        while (event := await subscriber.get()) is not None:
            if event.get("Action") in {DockerEvent.START, DockerEvent.DIE}:
                yield ContainerEvent(name=event["Actor"]["Attributes"]["name"], action=event["Action"])

    async def start(self, name: str) -> None:
        """Starts a container."""
        try:
            await (await self._common_client.containers.get(name)).start()
        except aiodocker.DockerError as error:
            raise ContainerError(str(error)) from error

    async def stop(self, name: str) -> None:
        """Stops a container."""
        try:
            await (await self._common_client.containers.get(name)).stop()
        except aiodocker.DockerError as error:
            raise ContainerError(str(error)) from error
