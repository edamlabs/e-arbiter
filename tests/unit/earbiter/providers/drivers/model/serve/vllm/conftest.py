"""tests/unit/earbiter/providers/drivers/model/serve/vllm: an in-process vLLM server and the driver opened on it."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from earbiter.providers.drivers.model.serve.vllm.driver import VllmDriver

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@dataclass
class FakeVllm:
    url: str = ""
    sleeping: bool = False
    status: int = 200
    body: str | None = None
    content_type: str = "application/json"
    hits: list[str] = field(default_factory=list)


@pytest.fixture
async def vllm() -> AsyncIterator[FakeVllm]:
    state = FakeVllm()

    async def is_sleeping(request: web.Request) -> web.Response:
        state.hits.append(request.path)
        text = state.body or f'{{"is_sleeping": {str(state.sleeping).lower()}}}'
        return web.Response(status=state.status, text=text, content_type=state.content_type)

    async def post(request: web.Request) -> web.Response:
        state.hits.append(f"{request.path}?{request.query_string}" if request.query_string else request.path)
        return web.Response(status=state.status)

    app = web.Application()
    app.add_routes([web.get("/is_sleeping", is_sleeping), web.post("/sleep", post), web.post("/wake_up", post)])
    async with TestServer(app, host="127.0.0.1", port=0) as server:
        state.url = str(server.make_url("")).rstrip("/")
        yield state


@pytest.fixture
async def driver() -> AsyncIterator[VllmDriver]:
    async with VllmDriver(timeout=5) as opened:
        yield opened
