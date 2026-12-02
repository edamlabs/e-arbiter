"""tests/unit/earbiter/api/test_app: the Docker gate between a client and a fake Docker, both on real Unix sockets."""

import asyncio
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

import aiohttp
import pytest
from aiohttp import web

from earbiter.api.app import GateApp

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from earbiter.logic.arbiters.infra.runner import ReconcileRunner


@dataclass
class FakeRunner:
    admits: set[str] = field(default_factory=set)
    delay: float = 0.0
    asked: list[str] = field(default_factory=list)

    async def request(self, ref: str) -> bool:
        self.asked.append(ref)
        await asyncio.sleep(self.delay)
        return ref in self.admits


@dataclass
class FakeDocker:
    socket: Path
    hits: list[tuple[str, str, bytes]] = field(default_factory=list)


@pytest.fixture
async def docker(tmp_path: Path) -> AsyncIterator[FakeDocker]:
    state = FakeDocker(socket=tmp_path / "docker.sock")

    async def anything(request: web.Request) -> web.StreamResponse:
        state.hits.append((request.method, request.path_qs, await request.read()))
        match request.path:
            case "/v1.47/events":
                response = web.StreamResponse()
                await response.prepare(request)
                await response.write(b'{"a":1}\n')
                await response.write(b'{"a":2}\n')
                await response.write_eof()
                return response
            case _:
                return web.json_response({"ok": True}, headers={"X-Docker": "1"})

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", anything)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.UnixSite(runner, str(state.socket)).start()
    yield state
    await runner.cleanup()


@pytest.fixture
def fake() -> FakeRunner:
    return FakeRunner(admits={"embed"})


@pytest.fixture
async def client(tmp_path: Path, docker: FakeDocker, fake: FakeRunner) -> AsyncIterator[aiohttp.ClientSession]:
    socket = tmp_path / "gate.sock"
    gate = GateApp(cast("ReconcileRunner", fake), upstream=docker.socket, socket=socket, timeout=0.5)
    async with gate, aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=str(socket))) as session:
        yield session
    assert not socket.exists()


@pytest.mark.parametrize("path", ["/v1.47/containers/embed/start", "/containers/embed/start"])
async def test_gate_admits_a_tenant_start(client: aiohttp.ClientSession, docker: FakeDocker, path: str) -> None:
    async with client.post(f"http://docker{path}") as response:
        assert response.status == HTTPStatus.NO_CONTENT
    assert docker.hits == []


async def test_gate_forwards_a_start_it_does_not_admit(client: aiohttp.ClientSession, docker: FakeDocker) -> None:
    async with client.post("http://docker/v1.47/containers/plain/start") as response:
        assert response.status == HTTPStatus.OK
    assert docker.hits == [("POST", "/v1.47/containers/plain/start", b"")]


async def test_gate_refuses_a_start_not_ready_in_time(
    client: aiohttp.ClientSession, docker: FakeDocker, fake: FakeRunner
) -> None:
    fake.delay = 5
    async with client.post("http://docker/v1.47/containers/embed/start") as response:
        assert response.status == HTTPStatus.SERVICE_UNAVAILABLE
    assert docker.hits == []


async def test_gate_forwards_every_other_call(client: aiohttp.ClientSession, docker: FakeDocker) -> None:
    async with client.post("http://docker/v1.47/containers/x/stop?t=5", data=b"{}") as response:
        assert response.status == HTTPStatus.OK
        assert response.headers["X-Docker"] == "1"
        assert await response.json() == {"ok": True}
    assert docker.hits == [("POST", "/v1.47/containers/x/stop?t=5", b"{}")]


async def test_gate_streams_events(client: aiohttp.ClientSession) -> None:
    async with client.get("http://docker/v1.47/events") as response:
        assert await response.read() == b'{"a":1}\n{"a":2}\n'


async def test_gate_before_open_raises(tmp_path: Path, fake: FakeRunner) -> None:
    gate = GateApp(cast("ReconcileRunner", fake), upstream=tmp_path / "d", socket=tmp_path / "g", timeout=1)
    with pytest.raises(RuntimeError):
        await gate.__aexit__(None, None, None)
