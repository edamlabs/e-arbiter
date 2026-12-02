"""logic/arbiters/arbiter/arbiter: GPU memory, device by device — elastic tenants get what the others leave."""

from functools import reduce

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
from earbiter.logic.ports.arbiters import ArbiterPort


class MemoryArbiter(ArbiterPort):
    """The memory arbiter: a pure function of the snapshot, so a second pass over its own result asks for nothing.

    Per device, residents are measured, bursts and exclusives reserve `max(request, measured)` while they run, a margin
    stays free, and what is left — the budget — goes to the elastic tenants by priority: each needs its `request` awake,
    a kvcached one shares the surplus as its KV limit. One that does not fit sleeps when other elastics take its room
    or a burst outranks it; when only tenants it outranks (or memory nobody declared) over-commit the card, it stays
    awake at its floor — held, reported: the newcomer meets the full card, never the engine already serving. A burst asked for is
    admitted only when every awake elastic of its priority or higher still fits beside it: it may shrink their KV,
    never sleep them; it waits otherwise. A pending exclusive is started
    only when every elastic of its device sleeps and no other exclusive runs. A tenant another running tenant needs is
    never put to sleep: the decision that would is held, with its reason."""

    __slots__ = ("_tolerance",)

    def __init__(self, tolerance: int) -> None:
        self._tolerance = tolerance

    ##### PRIVATE #####

    @staticmethod
    def _run_needed(tenants: list[Tenant]) -> dict[str, str]:
        """Each tenant some active tenant needs, with the name of one that needs it."""
        active = (t for t in tenants if t.phase in {Phase.AWAKE, Phase.PENDING})
        return {need: tenant.name for tenant in active for need in tenant.needs}

    @staticmethod
    def _run_budget(device: Device, tenants: list[Tenant]) -> int:
        """What the elastic tenants of a device may hold: the card, less the margin, what no tenant holds, and what the
        running tenants hold or reserve."""
        held = sum(
            t.measured if t.kind is TenantClass.RESIDENT else max(t.request, t.measured)
            for t in tenants
            if t.kind is not TenantClass.ELASTIC and t.phase is Phase.AWAKE
        )
        return device.total - device.margin - device.foreign - held

    @staticmethod
    def _run_sleep(elastic: Tenant, needed: dict[str, str], why: str) -> Action:
        """Sleep an elastic tenant, or hold when an active tenant needs it."""
        match needed.get(elastic.name):
            case None:
                return Sleep(elastic.name)
            case user:
                return Hold(elastic.name, f"{why}, but {user} needs it")

    def _run_exclusive(self, tenants: list[Tenant], budget: int, needed: dict[str, str]) -> list[Action]:
        """An exclusive tenant running or asked for: every elastic sleeps; the first one asked for starts once it may."""
        running = [t for t in tenants if t.kind is TenantClass.EXCLUSIVE and t.phase is Phase.AWAKE]
        pending = sorted(
            (t for t in tenants if t.kind is TenantClass.EXCLUSIVE and t.phase is Phase.PENDING),
            key=lambda t: (-t.priority, t.name),
        )
        awake = [t for t in tenants if t.kind is TenantClass.ELASTIC and t.phase is Phase.AWAKE]
        sleeps = [self._run_sleep(e, needed, "an exclusive tenant takes the card") for e in awake]
        waiting = [
            *(Hold(p.name, f"waits behind {pending[0].name}") for p in pending[1:]),
            *(
                Hold(b.name, "an exclusive tenant holds the card")
                for b in tenants
                if b.kind is TenantClass.BURST and b.phase is Phase.PENDING
            ),
        ]
        match (pending, running, awake):
            case ([], _, _):
                return [*sleeps, *waiting]
            case ([first, *_], [other, *_], _):
                return [*sleeps, Hold(first.name, f"{other.name} holds the card"), *waiting]
            case ([first, *_], [], [_, *_]):
                return [*sleeps, Hold(first.name, "elastic tenants are still awake"), *waiting]
            case ([first, *_], [], []) if first.request <= budget:
                return [Start(first.name), *waiting]
            case _:
                return [Hold(pending[0].name, f"needs {pending[0].request} bytes, {budget} free"), *waiting]

    @staticmethod
    def _run_fit(elastics: list[Tenant], budget: int, needed: dict[str, str]) -> tuple[frozenset[str], int]:
        """Greedy by priority: a tenant that fits takes its request; one that does not is skipped — unless an active
        tenant needs it awake, when what it holds still counts. The names that fit, and what is taken in all."""

        def take(acc: tuple[frozenset[str], int], tenant: Tenant) -> tuple[frozenset[str], int]:
            fits, taken = acc
            match (taken + tenant.request <= budget, tenant.phase is Phase.AWAKE and tenant.name in needed):
                case (True, _):
                    return fits | {tenant.name}, taken + tenant.request
                case (False, True):
                    return fits, taken + tenant.request
                case _:
                    return fits, taken

        return reduce(take, elastics, (frozenset(), 0))

    def _run_admit(
        self, elastics: list[Tenant], bursts: list[Tenant], budget: int, needed: dict[str, str]
    ) -> tuple[list[Tenant], int]:
        """The pending bursts admitted, by priority, and the budget their reservations leave: a burst is admitted only
        when every awake elastic of its priority or higher still fits with it."""

        def admit(acc: tuple[list[Tenant], int], burst: Tenant) -> tuple[list[Tenant], int]:
            admitted, left = acc
            ranked = [e for e in elastics if e.priority >= burst.priority]
            awake = {e.name for e in ranked if e.phase is Phase.AWAKE}
            reserve = max(burst.request, burst.measured)
            kept = awake <= self._run_fit(ranked, left - reserve, needed)[0]
            return ([*admitted, burst], left - reserve) if kept and reserve <= left else (admitted, left)

        return reduce(admit, sorted(bursts, key=lambda t: (-t.priority, t.name)), ([], budget))

    def _run_elastic(self, tenants: list[Tenant], budget: int, needed: dict[str, str]) -> list[Action]:
        """Elastic tenants by priority: each that fits stays or wakes, each that does not sleeps; kvcached ones share the
        rest, after the bursts admitted."""
        elastics = sorted(
            (t for t in tenants if t.kind is TenantClass.ELASTIC and t.phase is not Phase.PENDING),
            key=lambda t: (-t.priority, t.name),
        )
        pending = [t for t in tenants if t.kind is TenantClass.BURST and t.phase is Phase.PENDING]
        admitted, budget = self._run_admit(elastics, pending, budget, needed)
        fits, taken = self._run_fit(elastics, budget, needed)
        outranks = max(
            (
                t.priority
                for t in [*admitted, *tenants]
                if t.kind is TenantClass.BURST
                and t.phase is not Phase.STOPPED
                and (t.phase is Phase.AWAKE or t in admitted)
            ),
            default=None,
        )
        yields = {t.name for t in elastics if t.request <= budget or (outranks is not None and outranks > t.priority)}
        moves = [
            *(Wake(t.name) for t in elastics if t.name in fits and t.phase is not Phase.AWAKE),
            *(
                self._run_sleep(t, needed, "it does not fit")
                if t.name in yields
                else Hold(t.name, "the card is over-committed by tenants it outranks: kept awake at its floor")
                for t in elastics
                if t.name not in fits and t.phase is Phase.AWAKE
            ),
        ]
        kept = [t for t in elastics if t.phase is Phase.AWAKE and (t.name in fits or t.name not in yields)]
        return [
            *moves,
            *self._run_limits(kept, max(budget - taken - sum(t.request for t in kept if t.name not in fits), 0)),
            *self._run_bursts(pending, {t.name for t in admitted}, moves),
        ]

    @staticmethod
    def _run_bursts(pending: list[Tenant], admitted: set[str], moves: list[Action]) -> list[Action]:
        """A burst admitted starts once nothing of its card is still being put to sleep; one not admitted waits."""
        sleeping = any(isinstance(m, Sleep | Hold) for m in moves)
        return [
            Start(t.name)
            if t.name in admitted and not sleeping
            else Hold(
                t.name,
                "its card is not ready for it"
                if t.name in admitted
                else "it would put to sleep an elastic tenant of its priority or higher",
            )
            for t in pending
        ]

    def _run_limits(self, kept: list[Tenant], surplus: int) -> list[Action]:
        """The KV limit of each awake kvcached tenant: its floor plus its priority's share of the surplus."""
        kv = [t for t in kept if t.yields is Yield.KVCACHED]
        weight = sum(t.priority + 1 for t in kv) or 1
        targets = ((t, t.request - (t.measured - t.kv_charged) + surplus * (t.priority + 1) // weight) for t in kv)
        return [action for t, limit in targets if (action := self._run_limit(t, limit)) is not None]

    def _run_limit(self, tenant: Tenant, limit: int) -> Action | None:
        """One KV limit: held when the tenant's own footprint already passes its request, skipped when unchanged."""
        match (tenant.measured - tenant.kv_charged > tenant.request, tenant.kv_limit):
            case (True, _):
                return Hold(tenant.name, f"measured {tenant.measured} bytes passes its request of {tenant.request}")
            case (False, int() as current) if abs(current - limit) <= self._tolerance:
                return None
            case _:
                return SetLimit(tenant.name, limit)

    def _run_device(self, device: Device, tenants: list[Tenant], needed: dict[str, str]) -> list[Action]:
        """The actions of one device; `needed` spans every device, since a tenant may need one on another card. An
        exclusive is measured against the card less what its sleeping elastics still hold (their CUDA context)."""
        budget = self._run_budget(device, tenants)
        exclusive = any(t.kind is TenantClass.EXCLUSIVE and t.phase in {Phase.AWAKE, Phase.PENDING} for t in tenants)
        residue = sum(t.measured for t in tenants if t.kind is TenantClass.ELASTIC and t.phase is Phase.ASLEEP)
        return (
            self._run_exclusive(tenants, budget - residue, needed)
            if exclusive
            else self._run_elastic(tenants, budget, needed)
        )

    ############################################################

    ##### PUBLIC #####

    def run(self, state: State) -> tuple[Action, ...]:
        """The actions that bring every device of the snapshot inside its memory; empty when it already is."""
        needed = self._run_needed(list(state.tenants))
        return tuple(
            action
            for device in state.devices
            for action in self._run_device(device, [t for t in state.tenants if t.gpu == device.index], needed)
        )
