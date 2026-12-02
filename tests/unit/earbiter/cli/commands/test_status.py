"""tests/unit/earbiter/cli/commands/test_status: the status report — devices, tenants and the plan."""

from typing import TYPE_CHECKING

from earbiter.cli.commands.status import status
from earbiter.models.providers.model import KvUsage
from unit.earbiter.logic.arbiters.infra.conftest import GIB, FakeWorld

if TYPE_CHECKING:
    import pytest


async def test_status_prints_devices_tenants_and_plan(world: FakeWorld, capsys: pytest.CaptureFixture[str]) -> None:
    world.add(
        "vllm",
        used=18 * GIB,
        pid=1,
        **{"class": "elastic", "elastic": "kvcached", "request": "19GiB", "kv": "vllm", "needs": "embed"},
    )
    world.add("embed", used=GIB, pid=2, **{"class": "resident"})
    world.kv["vllm"] = KvUsage(charged=GIB, limit=2 * GIB)
    await status()
    out = capsys.readouterr().out
    assert "gpu 0: 24.0 GiB" in out
    assert "vllm" in out
    assert "needs embed" in out
    assert "SetLimit" in out


async def test_status_with_nothing_to_do(world: FakeWorld, capsys: pytest.CaptureFixture[str]) -> None:
    await status()
    assert "nothing to do" in capsys.readouterr().out
