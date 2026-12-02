"""tests/unit/earbiter/cli/test_lifespan: the composition root opens the providers and builds the runner on them."""

from typing import TYPE_CHECKING

from earbiter.api.app import GateApp
from earbiter.cli.lifespan import RunnerLifespan
from earbiter.infra.settings import Settings
from earbiter.logic.arbiters.infra.runner import ReconcileRunner

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from unit.earbiter.logic.arbiters.infra.conftest import FakeWorld


async def test_lifespan_builds_the_runner(world: FakeWorld) -> None:
    async with RunnerLifespan(Settings()) as runner:
        assert isinstance(runner, ReconcileRunner)
        _, actions = await runner.plan()
    assert actions == ()


async def test_lifespan_gate_none_without_a_socket(world: FakeWorld) -> None:
    lifespan = RunnerLifespan(Settings())
    async with lifespan as runner:
        assert await lifespan.gate(runner) is None


async def test_lifespan_gate_serves_until_closed(
    world: FakeWorld, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    socket = tmp_path / "gate.sock"
    monkeypatch.setenv("ARBITER_GATE", str(socket))
    monkeypatch.setenv("SABLIER_URL", "http://sablier:10000")
    lifespan = RunnerLifespan(Settings())
    async with lifespan as runner:
        assert isinstance(await lifespan.gate(runner), GateApp)
        assert socket.exists()
        assert runner._sessions is not None
    assert not socket.exists()
