"""tests/unit/earbiter/test_main: the console entry runs the tree on the process arguments."""

import asyncio
import sys
from importlib.metadata import version as distribution_version

from earbiter.cli.commands.version import DISTRIBUTION


async def test_main_runs_tree() -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "earbiter.main", "version", stdout=asyncio.subprocess.PIPE
    )
    out, _ = await process.communicate()
    assert process.returncode == 0
    assert out.decode().strip() == distribution_version(DISTRIBUTION)
