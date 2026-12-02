"""tests/unit/earbiter/logic/arbiters/infra/test_runner: the reconcile loop over fakes — what it sees, what it does, who writes."""

import asyncio
from contextlib import suppress
from typing import Final

import pytest

from earbiter.infra.errors import LabelError, LeadError
from earbiter.logic.arbiters.arbiter.models import Hold, Phase, SetLimit, Sleep, TenantClass, Wake
from earbiter.models.providers.compute import ContainerEvent, GpuMemory
from earbiter.models.providers.model import KvUsage
from unit.earbiter.logic.arbiters.infra.conftest import GIB, FakeWorld, build

URL: Final = "http://vllm"


def _house(world: FakeWorld) -> None:
    world.add(
        "vllm",
        used=18 * GIB,
        pid=1,
        **{"class": "elastic", "elastic": "kvcached", "request": "19GiB", "url": URL, "kv": "vllm"},
    )
    world.add("embed", used=2 * GIB, pid=2, **{"class": "resident"})
    world.add("plain", used=1 * GIB, pid=3)
    world.devices = [GpuMemory(0, 24 * GIB, 23 * GIB)]


async def test_plan_reads_tenants_and_memory_nobody_declared(world: FakeWorld) -> None:
    _house(world)
    state, actions = await build(world).plan()
    tenants = {t.name: t for t in state.tenants}
    assert set(tenants) == {"vllm", "embed"}
    assert tenants["vllm"].kind is TenantClass.ELASTIC
    assert tenants["vllm"].measured == 18 * GIB
    assert state.devices[0].foreign == 3 * GIB
    assert actions == (Sleep("vllm"),)


async def test_plan_phases_stopped_pending_asleep(world: FakeWorld) -> None:
    world.add("moss", running=False, **{"class": "exclusive", "request": "4GiB"})
    world.add("h2o", running=False, **{"class": "exclusive"})
    world.add("vllm", **{"class": "elastic", "url": URL})
    world.sleeping[URL] = True
    state, _ = await build(world).plan(frozenset({"moss"}))
    phases = {t.name: t.phase for t in state.tenants}
    assert phases == {"moss": Phase.PENDING, "h2o": Phase.STOPPED, "vllm": Phase.ASLEEP}


async def test_plan_kv_pool_read_for_kvcached(world: FakeWorld) -> None:
    _house(world)
    world.kv["vllm"] = KvUsage(charged=GIB, limit=2 * GIB)
    state, _ = await build(world).plan()
    vllm = next(t for t in state.tenants if t.name == "vllm")
    assert (vllm.kv_charged, vllm.kv_limit) == (GIB, 2 * GIB)


async def test_plan_engine_unreachable_keeps_the_tenant_as_seen(world: FakeWorld) -> None:
    world.add("vllm", **{"class": "elastic", "url": URL})
    world.failing.add(URL)
    state, _ = await build(world).plan()
    assert state.tenants[0].phase is Phase.AWAKE


async def test_plan_bad_labels_raise(world: FakeWorld) -> None:
    world.add("x", **{"class": "nonsense"})
    with pytest.raises(LabelError):
        await build(world).plan()


async def test_step_sleeps_through_the_engine_and_limits_kv(world: FakeWorld) -> None:
    _house(world)
    assert await build(world).step() == (Sleep("vllm"),)
    assert world.calls == [("sleep", URL)]
    world.devices = [GpuMemory(0, 24 * GIB, 4 * GIB)]
    world.processes = []
    world.sleeping[URL] = False
    actions = await build(world).step()
    assert isinstance(actions[0], SetLimit)
    assert world.calls[-1][0] == "limit"


async def test_step_stop_yielding_elastic_is_stopped_and_started(world: FakeWorld) -> None:
    world.add("llama", used=20 * GIB, pid=1, **{"class": "elastic", "elastic": "stop", "request": "20GiB"})
    world.add("burst", used=10 * GIB, pid=2, **{"class": "burst", "request": "10GiB"})
    world.devices = [GpuMemory(0, 24 * GIB, 24 * GIB)]
    await build(world).step()
    assert ("stop", "llama") in world.calls
    world.containers["llama"] = world.containers["llama"].__class__(
        "llama", "id-llama", False, world.containers["llama"].labels
    )
    del world.containers["burst"]
    world.processes = []
    world.devices = [GpuMemory(0, 24 * GIB, 0)]
    assert await build(world).step() == (Wake("llama"),)
    assert world.calls[-1] == ("start", "llama")


async def test_step_wakes_through_the_engine(world: FakeWorld) -> None:
    world.add("vllm", **{"class": "elastic", "url": URL, "request": "4GiB"})
    world.sleeping[URL] = True
    assert await build(world).step() == (Wake("vllm"),)
    assert world.calls == [("wake", URL)]


async def test_step_holds_a_needed_elastic(world: FakeWorld) -> None:
    world.add("vllm", used=12 * GIB, pid=1, **{"class": "elastic", "request": "20GiB", "url": URL})
    world.add("doc", used=10 * GIB, pid=2, **{"class": "burst", "request": "10GiB", "needs": "vllm"})
    world.add("orphan", used=5 * GIB, pid=3, **{"class": "elastic", "request": "10GiB", "url": "http://orphan"})
    world.devices = [GpuMemory(0, 32 * GIB, 27 * GIB)]
    actions = await build(world).step()
    assert [a.tenant for a in actions if isinstance(a, Hold)] == ["vllm"]
    assert not any(isinstance(a, Sleep) for a in actions)
    assert world.calls == []


async def test_step_an_elastic_without_a_way_to_yield_is_left_alone(world: FakeWorld) -> None:
    world.add("bare", used=20 * GIB, pid=1, **{"class": "elastic", "request": "20GiB"})
    world.add("doc", used=10 * GIB, pid=2, **{"class": "burst", "request": "10GiB"})
    world.devices = [GpuMemory(0, 24 * GIB, 30 * GIB)]
    assert await build(world).step() == (Sleep("bare"),)
    assert world.calls == []


async def test_step_provider_failure_is_logged_not_raised(world: FakeWorld) -> None:
    _house(world)
    world.devices = [GpuMemory(0, 24 * GIB, 20 * GIB)]
    world.processes = [p for p in world.processes if p.pid != 3]
    world.failing.add("vllm")
    actions = await build(world).step()
    assert isinstance(actions[0], SetLimit)
    assert world.calls == []


async def test_admit_alone_sleeps_then_starts(world: FakeWorld) -> None:
    _house(world)
    world.processes = [p for p in world.processes if p.pid != 3]
    world.devices = [GpuMemory(0, 24 * GIB, 20 * GIB)]
    world.add("moss", running=False, **{"class": "exclusive", "request": "10GiB"})

    async def freed() -> None:
        await world.until(("sleep", URL))
        world.processes = [p for p in world.processes if p.pid != 1]
        world.devices = [GpuMemory(0, 24 * GIB, 2 * GIB)]

    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        group.create_task(freed())
        await build(world).admit("moss")
    assert world.calls[-1] == ("start", "moss")


async def test_admit_led_asks_the_leader_and_waits(world: FakeWorld) -> None:
    world.add("moss", running=False, **{"class": "exclusive", "request": "10GiB"})
    runner = build(world, other_leads=True)

    async def leader() -> None:
        await world.until(("ask", "moss"))
        await runner._containers.start("moss")

    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        group.create_task(leader())
        await runner.admit("moss")
    assert world.calls[0] == ("ask", "moss")
    assert world.calls[-1] == ("drop", "moss")


async def test_run_refuses_a_second_writer(world: FakeWorld) -> None:
    with pytest.raises(LeadError):
        await build(world, other_leads=True).run()


async def test_run_serves_asks_and_drops_them(world: FakeWorld) -> None:
    world.add("moss", running=False, **{"class": "exclusive", "request": "4GiB"})
    world.asks.add("moss")
    world.events = [ContainerEvent(name="moss", action="start")]
    task = asyncio.create_task(build(world).run())
    async with asyncio.timeout(5):
        await world.until(("drop", "moss"))
        await world.passes(world.observed + 2)
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    assert ("start", "moss") in world.calls
    assert world.asks == set()
