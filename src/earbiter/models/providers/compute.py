"""models/providers/compute: what the compute providers report — GPU memory, its processes, containers and their events."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


##### MODELS #####
@dataclass(frozen=True, slots=True)
class GpuMemory:
    """One GPU's memory: its index, total and used bytes."""

    index: int
    total: int
    used: int


@dataclass(frozen=True, slots=True)
class GpuProcess:
    """One process holding GPU memory: its host PID, the GPU it is on, and its bytes."""

    pid: int
    gpu: int
    used: int


@dataclass(frozen=True, slots=True)
class Container:
    """One container: its name, id, labels, and whether it runs."""

    name: str
    id: str
    running: bool
    labels: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True, slots=True)
class ContainerEvent:
    """A container lifecycle event: what happened to which container."""

    name: str
    action: str
