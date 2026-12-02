"""tests/unit/earbiter/providers/drivers/model/serve/vllm/test_driver: the vLLM driver against a real local HTTP server."""

from typing import TYPE_CHECKING

import pytest

from earbiter.infra.errors import ServeError
from earbiter.providers.drivers.model.serve.vllm.driver import VllmDriver

if TYPE_CHECKING:
    from tests.unit.earbiter.providers.drivers.model.serve.vllm.conftest import FakeVllm


async def test_vllm_health_true_while_open(driver: VllmDriver) -> None:
    assert await driver.health() is True


async def test_vllm_health_false_before_open_and_after_close() -> None:
    closed = VllmDriver(timeout=5)
    assert await closed.health() is False
    async with closed:
        pass
    assert await closed.health() is False


@pytest.mark.parametrize("asleep", [True, False])
async def test_vllm_sleeping_reads_flag(driver: VllmDriver, vllm: FakeVllm, asleep: bool) -> None:
    vllm.sleeping = asleep
    assert await driver.sleeping(vllm.url) is asleep


async def test_vllm_sleeping_translates_http_error(driver: VllmDriver, vllm: FakeVllm) -> None:
    vllm.status = 500
    with pytest.raises(ServeError):
        await driver.sleeping(vllm.url)


@pytest.mark.parametrize("body", ["{}"], ids=["missing-key"])
async def test_vllm_sleeping_translates_bad_body(driver: VllmDriver, vllm: FakeVllm, body: str) -> None:
    vllm.body = body
    with pytest.raises(ServeError):
        await driver.sleeping(vllm.url)


async def test_vllm_sleep_posts_level_one(driver: VllmDriver, vllm: FakeVllm) -> None:
    await driver.sleep(vllm.url)
    assert vllm.hits == ["/sleep?level=1"]


async def test_vllm_wake_posts_wake_up(driver: VllmDriver, vllm: FakeVllm) -> None:
    await driver.wake(vllm.url)
    assert vllm.hits == ["/wake_up"]


@pytest.mark.parametrize("action", ["sleep", "wake"])
async def test_vllm_post_translates_http_error(driver: VllmDriver, vllm: FakeVllm, action: str) -> None:
    vllm.status = 500
    with pytest.raises(ServeError):
        await getattr(driver, action)(vllm.url)


async def test_vllm_sleeping_translates_non_json_content_type(driver: VllmDriver, vllm: FakeVllm) -> None:
    vllm.content_type = "text/plain"
    with pytest.raises(ServeError):
        await driver.sleeping(vllm.url)


async def test_vllm_use_before_open_raises() -> None:
    with pytest.raises(ServeError):
        await VllmDriver(timeout=5).sleeping("http://127.0.0.1:1")


async def test_sleeping_invalid_json_body_is_a_serve_error(vllm: FakeVllm, driver: VllmDriver) -> None:
    vllm.body = "{not json"
    with pytest.raises(ServeError):
        await driver.sleeping(vllm.url)
