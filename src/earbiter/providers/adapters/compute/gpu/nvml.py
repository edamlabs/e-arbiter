"""providers/adapters/compute/gpu/nvml: GPU memory through NVML, the NVIDIA management library, in process."""

import asyncio
from typing import TYPE_CHECKING, Self

import pynvml

from earbiter.infra.errors import GpuError
from earbiter.models.providers.base import Nature, ProviderSpec
from earbiter.models.providers.compute import GpuMemory, GpuProcess
from earbiter.ports.providers.compute import GpuPort

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType


class NvmlAdapter(GpuPort):
    """NVML: the library is initialised on enter and shut down on exit; every query runs off the loop."""

    spec = ProviderSpec(name="nvml", nature=Nature.ADAPTER, capability="gpu")

    ##### PRIVATE #####

    @staticmethod
    def _devices_read() -> tuple[GpuMemory, ...]:
        """Every device's memory, read synchronously."""
        handles = (pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount()))
        infos = (pynvml.nvmlDeviceGetMemoryInfo(h) for h in handles)
        return tuple(GpuMemory(index=i, total=int(m.total), used=int(m.used)) for i, m in enumerate(infos))

    @staticmethod
    def _processes_read() -> tuple[GpuProcess, ...]:
        """Every compute process on every device, read synchronously; a process the driver cannot size counts zero."""
        return tuple(
            GpuProcess(pid=int(p.pid), gpu=i, used=int(p.usedGpuMemory or 0))
            for i in range(pynvml.nvmlDeviceGetCount())
            for p in pynvml.nvmlDeviceGetComputeRunningProcesses(pynvml.nvmlDeviceGetHandleByIndex(i))
        )

    @staticmethod
    async def _common_call[T](read: Callable[[], T]) -> T:
        """A blocking NVML read off the loop, its failure translated at the border."""
        try:
            return await asyncio.to_thread(read)
        except pynvml.NVMLError as error:
            raise GpuError(str(error)) from error

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Initialises NVML."""
        await self._common_call(pynvml.nvmlInit)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Shuts NVML down."""
        await self._common_call(pynvml.nvmlShutdown)

    async def health(self) -> bool:
        """Whether NVML answers a device count."""
        try:
            await self._common_call(pynvml.nvmlDeviceGetCount)
        except GpuError:
            return False
        return True

    async def devices(self) -> tuple[GpuMemory, ...]:
        """Every GPU with its total and used bytes."""
        return await self._common_call(self._devices_read)

    async def processes(self) -> tuple[GpuProcess, ...]:
        """Every process holding GPU memory, on every GPU."""
        return await self._common_call(self._processes_read)
