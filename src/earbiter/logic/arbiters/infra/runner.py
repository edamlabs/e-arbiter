"""logic/arbiters/infra/runner: the reconcile loop — observe the world, let the arbiter decide, carry its actions out."""

import asyncio
import time
from collections import deque
from contextlib import suppress
from dataclasses import replace
from typing import TYPE_CHECKING, Final

from pydantic import ByteSize, TypeAdapter, ValidationError

from earbiter.infra.errors import LabelError, LeadError, ProviderError
from earbiter.infra.logger import logger
from earbiter.logic.arbiters.arbiter.models import (
    Action,
    Device,
    Hold,
    Phase,
    SetLimit,
    Sleep,
    Start,
    State,
    Tenant,
    TenantClass,
    Wake,
    Yield,
)
from earbiter.logic.arbiters.infra.bank import ADMITTED, RECENT, ActionKind, LabelKey, LabelSeparator
from earbiter.models.providers.store import ActionView, DeviceView, Snapshot, TenantView

if TYPE_CHECKING:
    from collections.abc import Mapping

    from earbiter.logic.ports.arbiters import ArbiterPort
    from earbiter.models.providers.compute import Container
    from earbiter.ports.providers.compute import ContainerPort, GpuPort, SessionPort
    from earbiter.ports.providers.model import KvPort, ServePort
    from earbiter.ports.providers.store import IntentPort, SnapshotPort

BYTES: Final[TypeAdapter[ByteSize]] = TypeAdapter(ByteSize)


class ReconcileRunner:
    """Level-triggered: every pass rebuilds the world from its sources, so a restart loses nothing and a missed event
    costs one tick. Docker events wake the loop at once; the tick covers what emits none (an engine growing its KV)."""

    def __init__(
        self,
        arbiter: ArbiterPort,
        *,
        gpu: GpuPort,
        containers: ContainerPort,
        serve: ServePort,
        kv: KvPort,
        intents: IntentPort,
        snapshots: SnapshotPort,
        sessions: SessionPort | None,
        prefix: str,
        margin: int,
        tick: float,
        ttl: float,
    ) -> None:
        self._arbiter = arbiter
        self._gpu = gpu
        self._containers = containers
        self._serve = serve
        self._kv = kv
        self._intents = intents
        self._snapshots = snapshots
        self._sessions = sessions
        self._recent: deque[ActionView] = deque(maxlen=RECENT)
        self._holds: frozenset[Hold] = frozenset()
        self._wake = asyncio.Event()
        self._ttl = ttl
        self._prefix = prefix
        self._margin = margin
        self._tick = tick

    ##### PRIVATE #####

    @staticmethod
    def _plan_phase(container: Container, pending: frozenset[str]) -> Phase:
        """Running is awake until the engine says it sleeps; stopped is pending when someone asked for it."""
        match (container.running, container.name in pending):
            case (True, _):
                return Phase.AWAKE
            case (False, True):
                return Phase.PENDING
            case _:
                return Phase.STOPPED

    def _plan_tenant(self, container: Container, measured: int, pending: frozenset[str]) -> Tenant:
        """A labelled container as a tenant; its phase refined later for sleeping engines."""
        labels = {k.removeprefix(self._prefix): v for k, v in container.labels.items() if k.startswith(self._prefix)}
        try:
            kind = TenantClass(labels[LabelKey.CLASS])
            return Tenant(
                name=container.name,
                kind=kind,
                gpu=int(labels.get(LabelKey.GPU, "0")),
                phase=self._plan_phase(container, pending),
                request=int(BYTES.validate_python(labels.get(LabelKey.REQUEST, "0"))),
                priority=int(labels.get(LabelKey.PRIORITY, "0")),
                yields=Yield(labels.get(LabelKey.YIELDS, Yield.SLEEP)),
                needs=frozenset(
                    n.strip() for n in labels.get(LabelKey.NEEDS, "").split(LabelSeparator.NEEDS) if n.strip()
                ),
                measured=measured,
                url=labels.get(LabelKey.URL),
                kv=labels.get(LabelKey.KV),
            )
        except (KeyError, ValueError, ValidationError) as error:
            msg = f"{container.name}: {error}"
            raise LabelError(msg) from error

    async def _plan_refine(self, tenant: Tenant) -> Tenant:
        """A running elastic engine's sleep state and KV pool, asked of the engine itself."""
        engine = tenant.kind is TenantClass.ELASTIC and tenant.phase is Phase.AWAKE
        try:
            asleep = engine and tenant.url is not None and await self._serve.sleeping(tenant.url)
            pool = (
                await self._kv.usage(tenant.name, tenant.kv)
                if engine and not asleep and tenant.yields is Yield.KVCACHED and tenant.kv is not None
                else None
            )
        except ProviderError as error:
            logger.warning("arbiter.observe.failed", tenant=tenant.name, error=str(error))
            return tenant
        return replace(
            tenant,
            phase=Phase.ASLEEP if asleep else tenant.phase,
            kv_charged=pool.charged if pool else 0,
            kv_limit=pool.limit if pool else None,
        )

    async def _plan_observe(self, pending: frozenset[str]) -> State:
        """The world now: devices, labelled containers as tenants, and the memory nobody declared."""
        devices, processes, containers = await asyncio.gather(
            self._gpu.devices(), self._gpu.processes(), self._containers.containers()
        )
        owners = await self._containers.owners(p.pid for p in processes)
        names = {c.id: c.name for c in containers}
        holders = [(names.get(owners.get(p.pid, ""), ""), p.used) for p in processes]
        measured = {c.name: sum(used for holder, used in holders if holder == c.name) for c in containers}
        labelled = [c for c in containers if f"{self._prefix}{LabelKey.CLASS}" in c.labels]
        tenants = await asyncio.gather(
            *(self._plan_refine(self._plan_tenant(c, measured[c.name], pending)) for c in labelled)
        )
        return State(
            devices=tuple(
                Device(
                    index=d.index,
                    total=d.total,
                    margin=self._margin,
                    foreign=max(d.used - sum(t.measured for t in tenants if t.gpu == d.index), 0),
                )
                for d in devices
            ),
            tenants=tuple(tenants),
        )

    async def _step_apply_one(self, action: Action, tenants: Mapping[str, Tenant]) -> None:
        """One action carried out the way its tenant yields; a provider's failure is logged, and the next pass retries."""
        tenant = tenants[action.tenant]
        try:
            match action, tenant.yields:
                case SetLimit(limit=limit), _ if tenant.kv is not None:
                    await self._kv.limit(tenant.name, tenant.kv, limit)
                case Sleep(), Yield.STOP:
                    await self._containers.stop(tenant.name)
                case Sleep(), _ if tenant.url is not None:
                    await self._serve.sleep(tenant.url)
                case Wake(), Yield.STOP:
                    await self._containers.start(tenant.name)
                case Wake(), _ if tenant.url is not None:
                    await self._serve.wake(tenant.url)
                case Start(), _:
                    await self._containers.start(tenant.name)
                case Hold(), _ if action in self._holds:
                    return
                case Hold(reason=reason), _:
                    logger.warning("arbiter.hold", tenant=tenant.name, reason=reason)
                    self._recent.append(self._common_view(action, time.time()))
                    return
                case _:
                    logger.error("arbiter.unreachable", tenant=tenant.name, action=type(action).__name__)
                    return
        except ProviderError as error:
            logger.error("arbiter.apply.failed", tenant=tenant.name, action=type(action).__name__, error=str(error))
            return
        logger.info("arbiter.applied", tenant=tenant.name, action=type(action).__name__, detail=repr(action))
        self._recent.append(self._common_view(action, time.time()))

    async def _step_apply(self, state: State, actions: tuple[Action, ...]) -> None:
        """The actions in order: a sleep lands before the start it makes room for. A hold is reported once, while it
        lasts."""
        tenants = {t.name: t for t in state.tenants}
        queue = deque(actions)
        while queue:
            await self._step_apply_one(queue.popleft(), tenants)
        self._holds = frozenset(a for a in actions if isinstance(a, Hold))

    @staticmethod
    def _common_view(action: Action, at: float | None) -> ActionView:
        """One action as a watcher reads it: its kind, its tenant, what it carries."""
        match action:
            case SetLimit(tenant=tenant, limit=limit):
                return ActionView(ActionKind.SET_LIMIT, tenant, BYTES.validate_python(limit).human_readable(), at)
            case Hold(tenant=tenant, reason=reason):
                return ActionView(ActionKind.HOLD, tenant, reason, at)
            case Sleep(tenant=tenant):
                return ActionView(ActionKind.SLEEP, tenant, "", at)
            case Wake(tenant=tenant):
                return ActionView(ActionKind.WAKE, tenant, "", at)
            case _:
                return ActionView(ActionKind.START, action.tenant, "", at)

    async def _run_expiries(self) -> dict[str, float]:
        """Each live session's expiry; none when no session keeper is wired or it does not answer."""
        match self._sessions:
            case None:
                return {}
            case sessions:
                try:
                    return await sessions.expiries()
                except ProviderError as error:
                    logger.warning("arbiter.sessions.failed", error=str(error))
                    return {}

    async def _run_publish(self, state: State, actions: tuple[Action, ...]) -> None:
        """The pass for whoever watches; a failure to publish never stops the loop."""
        expiries = await self._run_expiries()
        snapshot = Snapshot(
            at=time.time(),
            lead=True,
            devices=tuple(
                DeviceView(
                    index=d.index,
                    total=d.total,
                    used=d.foreign + sum(t.measured for t in state.tenants if t.gpu == d.index),
                    margin=d.margin,
                    foreign=d.foreign,
                )
                for d in state.devices
            ),
            tenants=tuple(
                TenantView(
                    name=t.name,
                    kind=t.kind,
                    gpu=t.gpu,
                    phase=t.phase,
                    request=t.request,
                    priority=t.priority,
                    yields=t.yields,
                    needs=tuple(sorted(t.needs)),
                    measured=t.measured,
                    kv_charged=t.kv_charged,
                    kv_limit=t.kv_limit,
                    expires_at=expiries.get(t.name),
                )
                for t in state.tenants
            ),
            plan=tuple(self._common_view(a, None) for a in actions),
            recent=tuple(self._recent),
        )
        try:
            await self._snapshots.write(snapshot)
        except ProviderError as error:
            logger.warning("arbiter.publish.failed", error=str(error))

    async def _common_pause(self, wake: asyncio.Event) -> None:
        """Until the next tick, or sooner when `wake` is set by a container event."""
        with suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), self._tick)
        wake.clear()

    async def _admit_running(self, name: str) -> bool:
        """Whether the container `name` runs now."""
        return any(c.name == name and c.running for c in await self._containers.containers())

    async def _admit_led(self, name: str) -> None:
        """Another process leads: ask it, and wait for the tenant to run."""
        await self._intents.ask(name)
        wake = asyncio.Event()
        try:
            while not await self._admit_running(name):
                await self._common_pause(wake)
        finally:
            await self._intents.drop(name)

    async def _admit_alone(self, name: str) -> None:
        """No process leads: lead, and run passes until the arbiter starts the tenant."""
        wake = asyncio.Event()
        while not any(isinstance(a, Start) and a.tenant == name for a in await self.step(frozenset({name}))):
            await self._common_pause(wake)

    def _request_admitted(self, container: Container, ref: str) -> bool:
        """Whether `ref` names this container, and the arbiter admits its starts."""
        named = ref in {container.name, container.id} or (len(ref) >= ADMITTED.PREFIX and container.id.startswith(ref))
        kind = container.labels.get(f"{self._prefix}{LabelKey.CLASS}")
        return named and kind in ADMITTED.CLASSES

    async def _run_events(self, wake: asyncio.Event) -> None:
        """Every container start or death wakes the loop at once."""
        events = self._containers.events()
        while (event := await anext(events, None)) is not None:
            logger.debug("arbiter.event", container=event.name, action=event.action)
            wake.set()

    ############################################################

    ##### PUBLIC #####

    async def plan(self, pending: frozenset[str] = frozenset()) -> tuple[State, tuple[Action, ...]]:
        """The world now and what the arbiter would do about it; nothing is carried out."""
        state = await self._plan_observe(pending)
        return state, self._arbiter.run(state)

    async def step(self, pending: frozenset[str] = frozenset()) -> tuple[Action, ...]:
        """One pass: observe, decide, carry out; the actions it took."""
        state, actions = await self.plan(pending)
        await self._step_apply(state, actions)
        return actions

    async def admit(self, name: str) -> None:
        """Start a burst or exclusive tenant safely; one writer only: the leading daemon is asked, or this process leads.
        The caller bounds the wait."""
        match await self._intents.lead():
            case True:
                await self._admit_alone(name)
            case _:
                await self._admit_led(name)

    async def request(self, ref: str) -> bool:
        """Start, through the leader, the burst or exclusive tenant a container name or id names, once its card is ready;
        False, and nothing done, when `ref` names no such tenant. The caller bounds the wait."""
        containers = await self._containers.containers()
        match next((c.name for c in containers if self._request_admitted(c, ref)), None):
            case None:
                return False
            case name:
                self._wake.set()
                await self._admit_led(name)
                return True

    async def run(self) -> None:
        """The loop, until cancelled: a pass on every container event and at every tick, with the asks of other
        processes; refused when another process already leads."""
        match await self._intents.lead():
            case False:
                msg = "another arbiter leads this host"
                raise LeadError(msg)
            case _:
                pass
        async with asyncio.TaskGroup() as group:
            group.create_task(self._run_events(self._wake))
            while True:
                state, actions = await self.plan(await self._intents.pending(self._ttl))
                await self._step_apply(state, actions)
                await self._run_publish(state, actions)
                started = {a.tenant for a in actions if isinstance(a, Start)}
                await asyncio.gather(*(self._intents.drop(name) for name in started))
                await self._common_pause(self._wake)
