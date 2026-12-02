"""tests/unit/earbiter/cli/commands/test_run: a tenant asked for is started once its card is ready."""

from typing import TYPE_CHECKING

from earbiter.cli.commands.run import run

if TYPE_CHECKING:
    from unit.earbiter.logic.arbiters.infra.conftest import FakeWorld


async def test_run_starts_the_tenant(world: FakeWorld) -> None:
    world.add("moss", running=False, **{"class": "exclusive", "request": "4GiB"})
    await run("moss")
    assert world.calls[-1] == ("start", "moss")
