"""tests/unit/earbiter/cli/commands/test_serve: the daemon runs passes until it is cancelled."""

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

from earbiter.cli.commands.serve import serve

if TYPE_CHECKING:
    from unit.earbiter.logic.arbiters.infra.conftest import FakeWorld


async def test_serve_runs_passes_until_cancelled(world: FakeWorld) -> None:
    task = asyncio.create_task(serve())
    async with asyncio.timeout(5):
        await world.passes(2)
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    assert world.observed >= 2
