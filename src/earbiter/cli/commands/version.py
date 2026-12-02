"""cli/commands/version: the installed e-arbiter version."""

from importlib.metadata import version as distribution_version
from typing import Final

DISTRIBUTION: Final[str] = "e-arbiter"


def version() -> str:
    """The installed e-arbiter version."""
    return distribution_version(DISTRIBUTION)
