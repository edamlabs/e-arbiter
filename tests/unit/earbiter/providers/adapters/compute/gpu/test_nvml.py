"""tests/unit/earbiter/providers/adapters/compute/gpu/test_nvml: NVML reads become models and its errors become GpuError."""

from types import SimpleNamespace
from typing import Final

import pynvml
import pytest

from earbiter.infra.errors import GpuError
from earbiter.models.providers.compute import GpuMemory, GpuProcess
from earbiter.providers.adapters.compute.gpu.nvml import NvmlAdapter

TOTAL: Final[int] = 24 * 2**30


@pytest.fixture
def nvml(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    ### two devices; device 1 holds a process the driver cannot size.
    state = SimpleNamespace(events=[], failing=None)

    def init() -> None:
        state.events.append("init")

    def shutdown() -> None:
        state.events.append("shutdown")

    def count() -> int:
        return (_ for _ in ()).throw(pynvml.NVMLError(pynvml.NVML_ERROR_UNINITIALIZED)) if state.failing else 2

    monkeypatch.setattr(pynvml, "nvmlInit", init)
    monkeypatch.setattr(pynvml, "nvmlShutdown", shutdown)
    monkeypatch.setattr(pynvml, "nvmlDeviceGetCount", count)
    monkeypatch.setattr(pynvml, "nvmlDeviceGetHandleByIndex", lambda i: i)
    monkeypatch.setattr(pynvml, "nvmlDeviceGetMemoryInfo", lambda h: SimpleNamespace(total=TOTAL, used=(h + 1) * 100))
    monkeypatch.setattr(
        pynvml,
        "nvmlDeviceGetComputeRunningProcesses",
        lambda h: [SimpleNamespace(pid=10 + h, usedGpuMemory=None if h else 512)],
    )
    return state


@pytest.fixture
async def adapter(nvml: SimpleNamespace) -> NvmlAdapter:
    return await NvmlAdapter().__aenter__()


async def test_nvml_enter_exit_initialises_then_shuts_down(nvml: SimpleNamespace) -> None:
    async with NvmlAdapter():
        assert nvml.events == ["init"]
    assert nvml.events == ["init", "shutdown"]


async def test_nvml_devices_reads_every_gpu(adapter: NvmlAdapter) -> None:
    assert await adapter.devices() == (GpuMemory(0, TOTAL, 100), GpuMemory(1, TOTAL, 200))


async def test_nvml_processes_counts_unsized_as_zero(adapter: NvmlAdapter) -> None:
    assert await adapter.processes() == (GpuProcess(10, 0, 512), GpuProcess(11, 1, 0))


async def test_nvml_health_true_when_count_answers(adapter: NvmlAdapter) -> None:
    assert await adapter.health() is True


async def test_nvml_health_false_when_nvml_fails(adapter: NvmlAdapter, nvml: SimpleNamespace) -> None:
    nvml.failing = True
    assert await adapter.health() is False


async def test_nvml_devices_translates_nvml_error(adapter: NvmlAdapter, nvml: SimpleNamespace) -> None:
    nvml.failing = True
    with pytest.raises(GpuError):
        await adapter.devices()
