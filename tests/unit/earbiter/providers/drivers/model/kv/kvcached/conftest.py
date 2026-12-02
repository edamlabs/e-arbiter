"""tests/unit/earbiter/providers/drivers/model/kv/kvcached: a fake Docker exec stream and the driver opened on it."""

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from earbiter.providers.drivers.model.kv.kvcached import driver as kvcached_module
from earbiter.providers.drivers.model.kv.kvcached.driver import KvcachedDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import aiodocker


@dataclass
class FakeStream:
    messages: list[SimpleNamespace]
    closed: bool = False

    async def __aenter__(self) -> FakeStream:
        return self

    async def read_out(self) -> SimpleNamespace | None:
        return self.messages.pop(0) if self.messages else None

    async def close(self) -> None:
        self.closed = True


@dataclass
class FakeExec:
    stream: FakeStream

    def start(self, **_: object) -> FakeStream:
        return self.stream


@dataclass
class FakeTarget:
    daemon: FakeDocker

    async def exec(self, command: list[str], **_: object) -> FakeExec:
        self.daemon.commands.append(command)
        return FakeExec(self.daemon.stream)


@dataclass
class FakeContainers:
    daemon: FakeDocker

    async def get(self, name: str) -> FakeTarget:
        self.daemon.fail()
        return FakeTarget(self.daemon)


@dataclass
class FakeDocker:
    error: aiodocker.DockerError | None = None
    closed: bool = False
    commands: list[list[str]] = field(default_factory=list)
    stream: FakeStream = field(default_factory=lambda: FakeStream([]))
    containers: FakeContainers = field(init=False)

    def __post_init__(self) -> None:
        self.containers = FakeContainers(self)

    def fail(self) -> None:
        match self.error:
            case None:
                return
            case error:
                raise error

    def answer(self, *lines: tuple[int, bytes]) -> None:
        self.stream = FakeStream([SimpleNamespace(stream=s, data=d) for s, d in lines])

    async def version(self) -> dict[str, Any]:
        self.fail()
        return {}

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def daemon(monkeypatch: pytest.MonkeyPatch) -> FakeDocker:
    fake = FakeDocker()
    monkeypatch.setattr(kvcached_module.aiodocker, "Docker", lambda: fake)
    return fake


@pytest.fixture
async def driver(daemon: FakeDocker) -> AsyncIterator[KvcachedDriver]:
    async with KvcachedDriver() as opened:
        yield opened
