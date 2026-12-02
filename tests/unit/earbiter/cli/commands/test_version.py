"""tests/unit/earbiter/cli/commands/test_version: the installed version."""

from importlib.metadata import version as distribution_version

from earbiter.cli.commands.version import DISTRIBUTION, version


async def test_version_matches_distribution() -> None:
    assert version() == distribution_version(DISTRIBUTION)
