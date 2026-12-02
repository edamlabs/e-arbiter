"""tests/unit/earbiter/providers/drivers/store/snapshot/file/test_driver: the snapshot file on a real directory."""

import json
import stat
from typing import TYPE_CHECKING

import pytest

from earbiter.infra.errors import SnapshotError
from earbiter.models.providers.store import ActionView, DeviceView, Snapshot, TenantView
from earbiter.providers.drivers.store.snapshot.file.bank import SnapshotPath
from earbiter.providers.drivers.store.snapshot.file.driver import FileSnapshotDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

SNAPSHOT = Snapshot(
    at=1.5,
    lead=True,
    devices=(DeviceView(index=0, total=24, used=20, margin=1, foreign=2),),
    tenants=(
        TenantView(
            name="vllm",
            kind="elastic",
            gpu=0,
            phase="awake",
            request=19,
            priority=0,
            yields="kvcached",
            needs=(),
            measured=18,
            kv_charged=0,
            kv_limit=None,
            expires_at=None,
        ),
    ),
    plan=(ActionView(kind="sleep", tenant="vllm", detail=""),),
)


@pytest.fixture
async def driver(tmp_path: Path) -> AsyncIterator[FileSnapshotDriver]:
    async with FileSnapshotDriver(tmp_path / "state") as opened:
        yield opened


async def test_file_health_true_once_opened(driver: FileSnapshotDriver) -> None:
    assert await driver.health() is True


async def test_file_write_publishes_readable_json(driver: FileSnapshotDriver, tmp_path: Path) -> None:
    await driver.write(SNAPSHOT)
    await driver.write(SNAPSHOT)
    path = tmp_path / "state" / SnapshotPath.STATE
    body = json.loads(path.read_text())
    assert body["version"] == 1
    assert body["tenants"][0]["kv_limit"] is None
    assert body["plan"][0] == {"kind": "sleep", "tenant": "vllm", "detail": "", "at": None}
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert not (tmp_path / "state" / SnapshotPath.TEMP).exists()


async def test_file_write_translates_os_error(driver: FileSnapshotDriver, tmp_path: Path) -> None:
    (tmp_path / "state" / SnapshotPath.TEMP).mkdir()
    with pytest.raises(SnapshotError):
        await driver.write(SNAPSHOT)


async def test_file_open_translates_os_error(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    with pytest.raises(SnapshotError):
        async with FileSnapshotDriver(tmp_path / "file" / "state"):
            pass
