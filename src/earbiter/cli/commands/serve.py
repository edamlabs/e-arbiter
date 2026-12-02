"""cli/commands/serve: the arbiter as a daemon — every container event and every tick, one reconcile pass."""

from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.logger import logger
from earbiter.infra.settings import Settings


async def serve() -> None:
    """Run the arbiter until interrupted."""
    async with RunnerLifespan(Settings()) as runner:
        logger.info("arbiter.serve.started")
        await runner.run()
