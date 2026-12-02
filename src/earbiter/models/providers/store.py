"""models/providers/store: what the arbiter publishes for whoever watches it — one snapshot of a pass."""

from dataclasses import dataclass, field


##### MODELS #####
@dataclass(frozen=True, slots=True)
class DeviceView:
    """One card as it was seen: its total, what it held, the headroom kept and what no tenant holds; bytes."""

    index: int
    total: int
    used: int
    margin: int
    foreign: int


@dataclass(frozen=True, slots=True)
class TenantView:
    """One tenant as it was seen, with its session's expiry (unix seconds) when a session holds it."""

    name: str
    kind: str
    gpu: int
    phase: str
    request: int
    priority: int
    yields: str
    needs: tuple[str, ...]
    measured: int
    kv_charged: int
    kv_limit: int | None
    expires_at: float | None


@dataclass(frozen=True, slots=True)
class ActionView:
    """One decision: its kind, its tenant, what it carries, and when it was carried out (None while only planned)."""

    kind: str
    tenant: str
    detail: str
    at: float | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One pass: when, whether this process leads, the cards, the tenants, what it decided, and the last actions done."""

    at: float
    lead: bool
    devices: tuple[DeviceView, ...]
    tenants: tuple[TenantView, ...]
    plan: tuple[ActionView, ...] = field(default=())
    recent: tuple[ActionView, ...] = field(default=())
    version: int = 1
