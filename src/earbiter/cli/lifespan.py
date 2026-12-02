"""cli/lifespan: the composition root — the one place that names a concretion, opens it, and builds the runner on it."""

from contextlib import AsyncExitStack
from typing import TYPE_CHECKING

from earbiter.api.app import GateApp
from earbiter.logic.arbiters.arbiter.arbiter import MemoryArbiter
from earbiter.logic.arbiters.infra.runner import ReconcileRunner
from earbiter.providers.adapters.compute.gpu.nvml import NvmlAdapter
from earbiter.providers.drivers.compute.container.docker.driver import DockerDriver
from earbiter.providers.drivers.compute.session.sablier.driver import SablierDriver
from earbiter.providers.drivers.model.kv.kvcached.driver import KvcachedDriver
from earbiter.providers.drivers.model.serve.vllm.driver import VllmDriver
from earbiter.providers.drivers.store.intent.file.driver import FileDriver
from earbiter.providers.drivers.store.snapshot.file.driver import FileSnapshotDriver

if TYPE_CHECKING:
    from types import TracebackType

    from earbiter.infra.settings import Settings


class RunnerLifespan:
    """Opens every provider on one exit stack and hands back the runner built on them; closes them in reverse."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._stack = AsyncExitStack()

    ##### PUBLIC #####

    async def __aenter__(self) -> ReconcileRunner:
        """The runner, every provider under it open."""
        st = self._settings
        enter = self._stack.enter_async_context
        sessions = (
            None
            if st.SABLIER_URL is None
            else await enter(SablierDriver(url=st.SABLIER_URL, timeout=st.SABLIER_TIMEOUT))
        )
        return ReconcileRunner(
            MemoryArbiter(tolerance=int(st.ARBITER_TOLERANCE)),
            gpu=await enter(NvmlAdapter()),
            containers=await enter(DockerDriver()),
            serve=await enter(VllmDriver(timeout=st.VLLM_TIMEOUT)),
            kv=await enter(KvcachedDriver()),
            intents=await enter(FileDriver(root=st.ARBITER_STATE)),
            snapshots=await enter(FileSnapshotDriver(root=st.ARBITER_STATE)),
            sessions=sessions,
            prefix=st.ARBITER_PREFIX,
            margin=int(st.ARBITER_MARGIN),
            tick=st.ARBITER_TICK,
            ttl=st.ARBITER_ADMIT_TIMEOUT,
        )

    async def gate(self, runner: ReconcileRunner) -> GateApp | None:
        """The Docker gate on `runner`, serving until the lifespan closes; none when no socket is configured."""
        st = self._settings
        match st.ARBITER_GATE:
            case None:
                return None
            case socket:
                return await self._stack.enter_async_context(
                    GateApp(runner, upstream=st.DOCKER_SOCKET, socket=socket, timeout=st.ARBITER_ADMIT_TIMEOUT)
                )

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Closes every provider, the last opened first."""
        await self._stack.aclose()
