"""tests/unit/earbiter/providers/drivers/store/intent/file/test_driver: the file intent store on a real directory."""

import os
import time
from typing import TYPE_CHECKING, Final

import pytest

from earbiter.infra.errors import IntentError
from earbiter.providers.drivers.store.intent.file.bank import IntentPath
from earbiter.providers.drivers.store.intent.file.driver import FileDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

OLD: Final[float] = 3600.0


@pytest.fixture
async def driver(tmp_path: Path) -> AsyncIterator[FileDriver]:
    async with FileDriver(tmp_path / "state") as opened:
        yield opened


async def test_file_health_true_once_opened(driver: FileDriver) -> None:
    assert await driver.health() is True


async def test_file_health_false_before_open(tmp_path: Path) -> None:
    assert await FileDriver(tmp_path / "state").health() is False


async def test_file_lead_taken_and_idempotent(driver: FileDriver) -> None:
    assert await driver.lead() is True
    assert await driver.lead() is True
    assert await driver.led() is True


async def test_file_lead_refused_to_second_driver(driver: FileDriver, tmp_path: Path) -> None:
    await driver.lead()
    async with FileDriver(tmp_path / "state") as other:
        assert await other.lead() is False
        assert await other.led() is True


async def test_file_led_false_when_nobody_leads(driver: FileDriver) -> None:
    assert await driver.led() is False


async def test_file_exit_releases_lead(tmp_path: Path) -> None:
    async with FileDriver(tmp_path / "state") as first:
        await first.lead()
    async with FileDriver(tmp_path / "state") as second:
        assert await second.lead() is True


async def test_file_ask_pending_drop(driver: FileDriver) -> None:
    await driver.ask("a")
    await driver.ask("b")
    assert await driver.pending(60) == frozenset({"a", "b"})
    await driver.drop("a")
    await driver.drop("a")
    assert await driver.pending(60) == frozenset({"b"})


async def test_file_pending_expires_old_asks(driver: FileDriver, tmp_path: Path) -> None:
    await driver.ask("old")
    await driver.ask("new")
    stale = tmp_path / "state" / IntentPath.ASKS / "old"
    os.utime(stale, (time.time() - OLD, time.time() - OLD))
    assert await driver.pending(60) == frozenset({"new"})
    assert stale.exists() is False


async def test_file_open_translates_os_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    with pytest.raises(IntentError):
        await FileDriver(blocker).__aenter__()
