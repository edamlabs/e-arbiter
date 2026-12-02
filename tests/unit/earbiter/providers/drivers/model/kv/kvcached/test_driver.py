"""tests/unit/earbiter/providers/drivers/model/kv/kvcached/test_driver: the kvcached driver over a fake exec stream."""

from typing import TYPE_CHECKING, Final

import aiodocker
import pytest

from earbiter.infra.errors import KvError
from earbiter.models.providers.model import KvUsage
from earbiter.providers.drivers.model.kv.kvcached.bank import UNLIMITED
from earbiter.providers.drivers.model.kv.kvcached.driver import KvcachedDriver

if TYPE_CHECKING:
    from tests.unit.earbiter.providers.drivers.model.kv.kvcached.conftest import FakeDocker

FAILURE: Final[aiodocker.DockerError] = aiodocker.DockerError(500, "boom")


async def test_kvcached_exit_closes_client(daemon: FakeDocker) -> None:
    async with KvcachedDriver():
        pass
    assert daemon.closed is True


async def test_kvcached_use_before_open_raises() -> None:
    with pytest.raises(KvError):
        await KvcachedDriver().health()


async def test_kvcached_health_true_when_daemon_answers(driver: KvcachedDriver) -> None:
    assert await driver.health() is True


async def test_kvcached_health_false_when_daemon_fails(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    daemon.error = FAILURE
    assert await driver.health() is False


async def test_kvcached_usage_reads_last_stdout_line(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    ### stderr is ignored, and only the last stdout line is the answer.
    daemon.answer((1, b"noise\n"), (2, b"warning\n"), (1, b'{"charged": 7, "limit": 100}\n'))
    assert await driver.usage("vllm", "kv") == KvUsage(charged=7, limit=100)
    assert daemon.commands[0][-1] == "kv"
    assert daemon.stream.closed is True


async def test_kvcached_usage_maps_unlimited_to_none(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    daemon.answer((1, f'{{"charged": 7, "limit": {UNLIMITED}}}'.encode()))
    assert await driver.usage("vllm", "kv") == KvUsage(charged=7, limit=None)


async def test_kvcached_limit_accepted(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    daemon.answer((1, b'{"status": "accepted"}'))
    await driver.limit("vllm", "kv", 42)
    assert daemon.commands[0][-2:] == ["kv", "42"]


async def test_kvcached_limit_refused_raises(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    daemon.answer((1, b'{"status": "rejected"}'))
    with pytest.raises(KvError):
        await driver.limit("vllm", "kv", 42)


async def test_kvcached_exec_translates_docker_error(driver: KvcachedDriver, daemon: FakeDocker) -> None:
    daemon.error = FAILURE
    with pytest.raises(KvError):
        await driver.usage("vllm", "kv")


@pytest.mark.parametrize("output", [b"", b"not json"], ids=["empty", "malformed"])
async def test_kvcached_exec_translates_bad_output(driver: KvcachedDriver, daemon: FakeDocker, output: bytes) -> None:
    daemon.answer((1, output))
    with pytest.raises(KvError):
        await driver.usage("vllm", "kv")
