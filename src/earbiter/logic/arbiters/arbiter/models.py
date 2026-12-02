"""logic/arbiters/arbiter/models: what the arbiter reads — tenants on devices — and what it decides — actions."""

from dataclasses import dataclass, field
from enum import StrEnum, auto


##### ENUMS #####
class TenantClass(StrEnum):
    """How a tenant holds GPU memory: elastic yields, resident is fixed, burst reserves while it runs, exclusive takes the card."""

    ELASTIC = auto()
    RESIDENT = auto()
    BURST = auto()
    EXCLUSIVE = auto()


class Yield(StrEnum):
    """How an elastic tenant gives memory back: its KV limit (kvcached), its weights out (sleep), or its process (stop)."""

    KVCACHED = auto()
    SLEEP = auto()
    STOP = auto()


class Phase(StrEnum):
    """Where a tenant is: running and awake, running but asleep, stopped, or asked for and not yet started."""

    AWAKE = auto()
    ASLEEP = auto()
    STOPPED = auto()
    PENDING = auto()


##### MODELS #####
@dataclass(frozen=True, slots=True)
class Tenant:
    """One GPU service as the arbiter sees it: what it declared, where it is, and what it holds now."""

    name: str
    kind: TenantClass
    gpu: int
    phase: Phase
    request: int = 0
    priority: int = 0
    yields: Yield = Yield.SLEEP
    needs: frozenset[str] = frozenset()
    measured: int = 0
    kv_charged: int = 0
    kv_limit: int | None = None
    url: str | None = None
    kv: str | None = None


@dataclass(frozen=True, slots=True)
class Device:
    """One GPU: its total memory, the headroom kept free, and what is held there by no tenant (foreign processes, the
    driver's own context, a desktop) — measured, never given away."""

    index: int
    total: int
    margin: int
    foreign: int = 0


@dataclass(frozen=True, slots=True)
class State:
    """The world in one snapshot: the devices and every tenant on them."""

    devices: tuple[Device, ...]
    tenants: tuple[Tenant, ...] = field(default=())


@dataclass(frozen=True, slots=True)
class SetLimit:
    """Cap an elastic tenant's KV memory at `limit` bytes."""

    tenant: str
    limit: int


@dataclass(frozen=True, slots=True)
class Sleep:
    """Put an elastic tenant to sleep (or stop it, as it yields): its memory goes back to the card."""

    tenant: str


@dataclass(frozen=True, slots=True)
class Wake:
    """Wake (or start) an elastic tenant that fits again."""

    tenant: str


@dataclass(frozen=True, slots=True)
class Start:
    """Start a pending exclusive tenant: the card is ready for it."""

    tenant: str


@dataclass(frozen=True, slots=True)
class Hold:
    """A decision the arbiter cannot carry out safely, and why: nothing is done for this tenant."""

    tenant: str
    reason: str


type Action = SetLimit | Sleep | Wake | Start | Hold
