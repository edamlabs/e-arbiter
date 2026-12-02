"""tests/unit/earbiter/providers/drivers/compute/session/sablier/test_driver: the Sablier driver against a local server."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from earbiter.infra.errors import SessionError
from earbiter.providers.drivers.compute.session.sablier.driver import SablierDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

METRICS: Final = """# HELP sablier_session_expires_at_timestamp_seconds Unix timestamp.
# TYPE sablier_session_expires_at_timestamp_seconds gauge
sablier_session_expires_at_timestamp_seconds{group="embed",instance="embed-tei"} 1.7646822e+09
sablier_session_expires_at_timestamp_seconds{group="",instance="reranker-tei"} 1764682300
# TYPE sablier_instance_stops_total counter
sablier_instance_stops_total{instance="embed-tei",reason="expired"} 3
"""


@dataclass
class FakeSablier:
    url: str = ""
    status: int = 200
    body: str = METRICS


@pytest.fixture
async def sablier() -> AsyncIterator[FakeSablier]:
    state = FakeSablier()

    async def metrics(_: web.Request) -> web.Response:
        return web.Response(status=state.status, text=state.body)

    app = web.Application()
    app.add_routes([web.get("/metrics", metrics)])
    async with TestServer(app, host="127.0.0.1", port=0) as server:
        state.url = str(server.make_url("")).rstrip("/")
        yield state


@pytest.fixture
async def driver(sablier: FakeSablier) -> AsyncIterator[SablierDriver]:
    async with SablierDriver(url=sablier.url, timeout=5) as opened:
        yield opened


async def test_sablier_expiries_reads_every_session(driver: SablierDriver) -> None:
    assert await driver.expiries() == {"embed-tei": 1.7646822e09, "reranker-tei": 1764682300.0}


async def test_sablier_expiries_empty_without_sessions(driver: SablierDriver, sablier: FakeSablier) -> None:
    sablier.body = "# nothing\n"
    assert await driver.expiries() == {}


@pytest.mark.parametrize(("status", "body"), [(500, ""), (200, "garbage{{{ 1\n")], ids=["http", "body"])
async def test_sablier_expiries_translates_errors(
    driver: SablierDriver, sablier: FakeSablier, status: int, body: str
) -> None:
    sablier.status, sablier.body = status, body
    with pytest.raises(SessionError):
        await driver.expiries()


async def test_sablier_health_follows_the_endpoint(driver: SablierDriver, sablier: FakeSablier) -> None:
    assert await driver.health() is True
    sablier.status = 503
    assert await driver.health() is False


async def test_sablier_before_open_raises() -> None:
    with pytest.raises(SessionError):
        await SablierDriver(url="http://x", timeout=1).expiries()
