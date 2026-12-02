"""tests/unit/earbiter/providers/drivers/compute/container/docker: a fake Docker daemon and the driver opened on it."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest

from earbiter.providers.drivers.compute.container.docker import driver as docker_module
from earbiter.providers.drivers.compute.container.docker.driver import DockerDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    import aiodocker


@dataclass
class FakeContainer:
    calls: list[str]

    async def start(self) -> None:
        self.calls.append("start")

    async def stop(self) -> None:
        self.calls.append("stop")


@dataclass
class FakeEvents:
    queue: list[dict[str, Any] | None] = field(default_factory=list)

    def subscribe(self, **_: object) -> FakeEvents:
        return self

    async def get(self) -> dict[str, Any] | None:
        return self.queue.pop(0) if self.queue else None


type Listing = list[dict[str, Any]]


@dataclass
class FakeContainers:
    daemon: FakeDocker
    listed: Listing = field(default_factory=list)

    async def list(self, **_: object) -> Listing:
        return self.daemon.fail() or self.listed

    async def get(self, name: str) -> FakeContainer:
        self.daemon.fail()
        return FakeContainer(self.daemon.calls)


@dataclass
class FakeDocker:
    error: aiodocker.DockerError | None = None
    closed: bool = False
    calls: list[str] = field(default_factory=list)
    events: FakeEvents = field(default_factory=FakeEvents)
    containers: FakeContainers = field(init=False)

    def __post_init__(self) -> None:
        self.containers = FakeContainers(self)

    def fail(self) -> None:
        match self.error:
            case None:
                return
            case error:
                raise error

    async def version(self) -> dict[str, str]:
        self.fail()
        return {}

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def daemon(monkeypatch: pytest.MonkeyPatch) -> FakeDocker:
    fake = FakeDocker()
    monkeypatch.setattr(docker_module.aiodocker, "Docker", lambda: fake)
    return fake


@pytest.fixture
async def driver(daemon: FakeDocker) -> AsyncIterator[DockerDriver]:
    async with DockerDriver() as opened:
        yield opened


@pytest.fixture
def cgroups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ### the driver reads /proc/<pid>/cgroup: point its path format at tmp files named by pid.
    class FakeProcPath:
        CGROUP = f"{tmp_path}/{{pid}}"

    monkeypatch.setattr(docker_module, "ProcPath", FakeProcPath)
    return tmp_path
