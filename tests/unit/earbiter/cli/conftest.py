"""tests/unit/earbiter/cli/conftest: the composition root on fakes — every provider class swapped for a fake of its port."""

from typing import TYPE_CHECKING

import pytest

from earbiter.cli import lifespan
from unit.earbiter.logic.arbiters.infra.conftest import (
    FakeContainers,
    FakeGpu,
    FakeIntents,
    FakeKv,
    FakeServe,
    FakeSessions,
    FakeSnapshots,
    FakeWorld,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeWorld:
    """A fake world the composition root opens its providers on, and a state directory of its own."""
    shared = FakeWorld()
    monkeypatch.setattr(lifespan, "NvmlAdapter", lambda: FakeGpu(shared))
    monkeypatch.setattr(lifespan, "DockerDriver", lambda: FakeContainers(shared))
    monkeypatch.setattr(lifespan, "VllmDriver", lambda timeout: FakeServe(shared))
    monkeypatch.setattr(lifespan, "KvcachedDriver", lambda: FakeKv(shared))
    monkeypatch.setattr(lifespan, "FileDriver", lambda root: FakeIntents(shared))
    monkeypatch.setattr(lifespan, "FileSnapshotDriver", lambda root: FakeSnapshots(shared))
    monkeypatch.setattr(lifespan, "SablierDriver", lambda url, timeout: FakeSessions(shared))
    monkeypatch.setenv("ARBITER_STATE", str(tmp_path))
    monkeypatch.setenv("ARBITER_TICK", "0.01")
    return shared
