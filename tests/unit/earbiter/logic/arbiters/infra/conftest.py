"""tests/unit/earbiter/logic/arbiters/infra/conftest: fakes of every port the runner stands on, recording what it asks."""

import asyncio
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Self

import pytest

from earbiter.infra.errors import KvError, ServeError, SessionError, SnapshotError
from earbiter.logic.arbiters.arbiter.arbiter import MemoryArbiter
from earbiter.logic.arbiters.infra.runner import ReconcileRunner
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.models.providers.compute import Container, ContainerEvent, GpuMemory, GpuProcess
from earbiter.models.providers.model import KvUsage
from earbiter.ports.providers.compute import ContainerPort, GpuPort, SessionPort
from earbiter.ports.providers.model import KvPort, ServePort
from earbiter.ports.providers.store import IntentPort, SnapshotPort

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable
    from types import TracebackType

    from earbiter.models.providers.store import Snapshot

GIB: Final = 2**30
SPEC: Final = ProviderSpec(name="fake", nature=Nature.DRIVER, capability="fake")


@dataclass
class FakeWorld:
    """One shared world every fake port reads and writes."""

    devices: list[GpuMemory] = field(default_factory=lambda: [GpuMemory(0, 24 * GIB, 0)])
    processes: list[GpuProcess] = field(default_factory=list)
    containers: dict[str, Container] = field(default_factory=dict)
    pids: dict[int, str] = field(default_factory=dict)
    sleeping: dict[str, bool] = field(default_factory=dict)
    kv: dict[str, KvUsage] = field(default_factory=dict)
    events: list[ContainerEvent] = field(default_factory=list)
    calls: list[tuple[str, ...]] = field(default_factory=list)
    asks: set[str] = field(default_factory=set)
    leader: bool = False
    failing: set[str] = field(default_factory=set)
    snapshots: list[Snapshot] = field(default_factory=list)
    expiries: dict[str, float] = field(default_factory=dict)
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)
    observed: int = 0

    async def observe(self) -> None:
        """One observation of the world, and every waiter woken."""
        async with self.changed:
            self.observed += 1
            self.changed.notify_all()

    async def passes(self, times: int) -> None:
        """Until the world has been observed `times` times."""
        async with self.changed:
            await self.changed.wait_for(lambda: self.observed >= times)

    async def record(self, *call: str) -> None:
        """One call to a fake, and every waiter woken."""
        async with self.changed:
            self.calls.append(call)
            self.changed.notify_all()

    async def until(self, call: tuple[str, ...]) -> None:
        """Until `call` has been made."""
        async with self.changed:
            await self.changed.wait_for(lambda: call in self.calls)

    def add(self, name: str, *, running: bool = True, used: int = 0, pid: int = 0, **labels: str) -> None:
        """A container with arbiter labels and, when `used`, one GPU process."""
        self.containers[name] = Container(
            name=name,
            id=f"id-{name}",
            running=running,
            labels=MappingProxyType({f"arbiter.{k}": v for k, v in labels.items()}),
        )
        self.processes += [GpuProcess(pid=pid, gpu=0, used=used)] if used else []
        self.pids |= {pid: f"id-{name}"} if used else {}


class _Base:
    spec = SPEC

    def __init__(self, world: FakeWorld) -> None:
        self.world = world

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def health(self) -> bool:
        return True


class FakeGpu(_Base, GpuPort):
    async def devices(self) -> tuple[GpuMemory, ...]:
        await self.world.observe()
        return tuple(self.world.devices)

    async def processes(self) -> tuple[GpuProcess, ...]:
        return tuple(self.world.processes)


class FakeContainers(_Base, ContainerPort):
    async def containers(self) -> tuple[Container, ...]:
        return tuple(self.world.containers.values())

    async def owners(self, pids: Iterable[int]) -> dict[int, str]:
        return {p: self.world.pids[p] for p in pids if p in self.world.pids}

    async def events(self) -> AsyncIterator[ContainerEvent]:
        for event in self.world.events:
            yield event

    async def start(self, name: str) -> None:
        await self.world.record("start", name)
        old = self.world.containers[name]
        self.world.containers[name] = Container(old.name, old.id, True, old.labels)

    async def stop(self, name: str) -> None:
        await self.world.record("stop", name)


class FakeServe(_Base, ServePort):
    async def sleeping(self, url: str) -> bool:
        match url in self.world.failing:
            case True:
                msg = f"{url} down"
                raise ServeError(msg)
            case False:
                return self.world.sleeping.get(url, False)

    async def sleep(self, url: str) -> None:
        await self.world.record("sleep", url)
        self.world.sleeping[url] = True

    async def wake(self, url: str) -> None:
        await self.world.record("wake", url)
        self.world.sleeping[url] = False


class FakeKv(_Base, KvPort):
    async def usage(self, container: str, instance: str) -> KvUsage:
        return self.world.kv.get(container, KvUsage(charged=0, limit=None))

    async def limit(self, container: str, instance: str, limit: int) -> None:
        match container in self.world.failing:
            case True:
                msg = f"{container} refused"
                raise KvError(msg)
            case False:
                await self.world.record("limit", container, str(limit))


class FakeIntents(_Base, IntentPort):
    def __init__(self, world: FakeWorld, *, other_leads: bool = False) -> None:
        super().__init__(world)
        self.other_leads = other_leads

    async def lead(self) -> bool:
        self.world.leader = not self.other_leads
        return self.world.leader

    async def led(self) -> bool:
        return self.other_leads or self.world.leader

    async def ask(self, name: str) -> None:
        self.world.asks.add(name)
        await self.world.record("ask", name)

    async def drop(self, name: str) -> None:
        self.world.asks.discard(name)
        await self.world.record("drop", name)

    async def pending(self, ttl: float) -> frozenset[str]:
        return frozenset(self.world.asks)


class FakeSnapshots(_Base, SnapshotPort):
    async def write(self, snapshot: Snapshot) -> None:
        match "snapshot" in self.world.failing:
            case True:
                msg = "disk full"
                raise SnapshotError(msg)
            case False:
                self.world.snapshots.append(snapshot)
                await self.world.record("publish")


class FakeSessions(_Base, SessionPort):
    async def expiries(self) -> dict[str, float]:
        match "sessions" in self.world.failing:
            case True:
                msg = "sablier down"
                raise SessionError(msg)
            case False:
                return dict(self.world.expiries)


@pytest.fixture
def world() -> FakeWorld:
    """An empty 24 GiB card."""
    return FakeWorld()


def build(world: FakeWorld, *, other_leads: bool = False, sessions: bool = True) -> ReconcileRunner:
    """The runner on fakes of every port, over `world`."""
    return ReconcileRunner(
        MemoryArbiter(tolerance=64 * 2**20),
        gpu=FakeGpu(world),
        containers=FakeContainers(world),
        serve=FakeServe(world),
        kv=FakeKv(world),
        intents=FakeIntents(world, other_leads=other_leads),
        snapshots=FakeSnapshots(world),
        sessions=FakeSessions(world) if sessions else None,
        prefix="arbiter.",
        margin=GIB,
        tick=0.01,
        ttl=60.0,
    )
