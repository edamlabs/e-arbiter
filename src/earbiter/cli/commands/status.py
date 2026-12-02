"""cli/commands/status: what every GPU holds, who declares what, and what the arbiter would do — nothing is changed."""

from typing import Final

from rich.console import Console

from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.settings import Settings

GIB: Final[int] = 2**30
DEVICE: Final[str] = "gpu {index}: {total:.1f} GiB, margin {margin:.1f}, held by no tenant {foreign:.1f}"
TENANT: Final[str] = (
    "  {name:<16} {kind:<9} gpu {gpu}  {phase:<7} request {request:5.1f}  measured {measured:5.1f}  "
    "kv {kv:4.1f}/{limit}  needs {needs}"
)


async def status() -> None:
    """Print every device and tenant, and the actions the arbiter would take now."""
    async with RunnerLifespan(Settings()) as runner:
        state, actions = await runner.plan()
    devices = [
        DEVICE.format(index=d.index, total=d.total / GIB, margin=d.margin / GIB, foreign=d.foreign / GIB)
        for d in state.devices
    ]
    tenants = [
        TENANT.format(
            name=t.name,
            kind=t.kind,
            gpu=t.gpu,
            phase=t.phase,
            request=t.request / GIB,
            measured=t.measured / GIB,
            kv=t.kv_charged / GIB,
            limit="-" if t.kv_limit is None else f"{t.kv_limit / GIB:.1f}",
            needs=",".join(sorted(t.needs)) or "-",
        )
        for t in sorted(state.tenants, key=lambda t: (t.gpu, t.kind, t.name))
    ]
    plan = [f"  {action!r}" for action in actions] or ["  nothing to do"]
    Console().print("\n".join([*devices, "tenants:", *tenants, "plan:", *plan]), highlight=False)
