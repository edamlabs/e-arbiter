"""cli/commands/run: start a burst or exclusive tenant the safe way — what its card cannot hold beside it sleeps first."""

import asyncio

from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.logger import logger
from earbiter.infra.settings import Settings


async def run(name: str) -> None:
    """Start the tenant NAME once its card is ready for it."""
    settings = Settings()
    async with RunnerLifespan(settings) as runner, asyncio.timeout(settings.ARBITER_ADMIT_TIMEOUT):
        await runner.admit(name)
    logger.info("arbiter.run.started", tenant=name)
