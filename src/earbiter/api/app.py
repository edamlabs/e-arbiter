"""api/app: the Docker gate — the Docker Engine API on a Unix socket for a scale-to-zero keeper: a tenant's start is
admitted by the arbiter first, every other call goes through untouched."""

import asyncio
from http import HTTPStatus
from typing import TYPE_CHECKING, Final, Self

import aiohttp
from aiohttp import web

from earbiter.infra.logger import logger

if TYPE_CHECKING:
    from pathlib import Path
    from types import TracebackType

    from earbiter.logic.arbiters.infra.runner import ReconcileRunner

##### CONSTANTS #####
START: Final[tuple[str, ...]] = ("/containers/{ref}/start", "/{version}/containers/{ref}/start")
UPSTREAM: Final[str] = "http://docker"
HOP: Final[frozenset[str]] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)


class GateApp:
    """A Docker socket in front of the real one: Sablier starts a GPU tenant through it, and the start returns only once
    the arbiter has made room and started it; a container the arbiter does not admit is started by Docker as asked."""

    def __init__(self, runner: ReconcileRunner, *, upstream: Path, socket: Path, timeout: float) -> None:
        self._runner = runner
        self._upstream = upstream
        self._socket = socket
        self._timeout = timeout
        self._client: aiohttp.ClientSession | None = None
        self._site: web.AppRunner | None = None

    ##### PRIVATE #####

    @property
    def _common_client(self) -> aiohttp.ClientSession:
        """The open client to the real socket; serving before `async with` is a bug of the caller."""
        match self._client:
            case None:
                msg = "GateApp used before it was opened"
                raise RuntimeError(msg)
            case client:
                return client

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Opens the client to the real Docker and starts serving on the gate's socket."""
        self._client = aiohttp.ClientSession(
            connector=aiohttp.UnixConnector(path=str(self._upstream)), timeout=aiohttp.ClientTimeout(total=None)
        )
        app = web.Application()
        app.router.add_routes([web.post(path, self.start) for path in START])
        app.router.add_route("*", "/{tail:.*}", self.forward)
        self._site = web.AppRunner(app, access_log=None)
        await self._site.setup()
        self._socket.unlink(missing_ok=True)
        await web.UnixSite(self._site, str(self._socket)).start()
        logger.info("arbiter.gate.serving", socket=str(self._socket))
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Stops serving, removes the socket, closes the client."""
        match self._site:
            case None:
                pass
            case site:
                await site.cleanup()
        self._socket.unlink(missing_ok=True)
        await self._common_client.close()
        self._client = None
        self._site = None

    async def forward(self, request: web.Request) -> web.StreamResponse:
        """The call as it came, to the real Docker; its answer streamed back as it comes (events, logs)."""
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
        async with self._common_client.request(
            request.method, UPSTREAM + request.path_qs, headers=headers, data=await request.read()
        ) as upstream:
            response = web.StreamResponse(
                status=upstream.status,
                headers={k: v for k, v in upstream.headers.items() if k.lower() not in HOP},
            )
            await response.prepare(request)
            async for chunk in upstream.content.iter_any():
                await response.write(chunk)
            await response.write_eof()
            return response

    async def start(self, request: web.Request) -> web.StreamResponse:
        """A start: the arbiter's tenant waits for its admission; any other container goes straight to Docker."""
        ref = request.match_info["ref"]
        try:
            async with asyncio.timeout(self._timeout):
                admitted = await self._runner.request(ref)
        except TimeoutError:
            logger.warning("arbiter.gate.timeout", container=ref)
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE, text="arbiter: card not ready in time")
        match admitted:
            case True:
                logger.info("arbiter.gate.admitted", container=ref)
                return web.Response(status=HTTPStatus.NO_CONTENT)
            case _:
                return await self.forward(request)
