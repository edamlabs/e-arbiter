"""tests/unit/earbiter/cli/test_app: the tree carries every command."""

from importlib.metadata import version as distribution_version

import pytest

from earbiter.cli.app import build
from earbiter.cli.commands.version import DISTRIBUTION


async def test_build_runs_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        build()(["version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == distribution_version(DISTRIBUTION)
