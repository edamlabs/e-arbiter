"""cli/commands/serve: the arbiter as a daemon — every container event and every tick, one reconcile pass; and, when
configured, the Docker gate a scale-to-zero keeper starts tenants through."""

from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.logger import logger
from earbiter.infra.settings import Settings


async def serve() -> None:
    """Run the arbiter until interrupted."""
    lifespan = RunnerLifespan(Settings())
    async with lifespan as runner:
        await lifespan.gate(runner)
        logger.info("arbiter.serve.started")
        await runner.run()
