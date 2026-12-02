"""tests/unit/earbiter/cli/test_lifespan: the composition root opens the providers and builds the runner on them."""

from typing import TYPE_CHECKING

from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.settings import Settings
from earbiter.logic.arbiters.infra.runner import ReconcileRunner

if TYPE_CHECKING:
    from unit.earbiter.logic.arbiters.infra.conftest import FakeWorld


async def test_lifespan_builds_the_runner(world: FakeWorld) -> None:
    async with RunnerLifespan(Settings()) as runner:
        assert isinstance(runner, ReconcileRunner)
        _, actions = await runner.plan()
    assert actions == ()
