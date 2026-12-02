"""providers/drivers/compute/container/docker/bank: the Docker words the driver speaks."""

import re
from enum import StrEnum
from typing import Final

### a container id in a cgroup path: 64 hex digits, as both cgroup v1 and v2 (docker-<id>.scope) spell it.
CONTAINER_ID: Final[re.Pattern[str]] = re.compile(r"([0-9a-f]{64})")


##### BANK #####
class DockerEvent(StrEnum):
    """The event type the driver follows, and the lifecycle actions that change who holds GPU memory."""

    TYPE = "container"
    START = "start"
    DIE = "die"


class ProcPath(StrEnum):
    """Where the kernel tells which cgroup, and so which container, a host PID runs in."""

    CGROUP = "/proc/{pid}/cgroup"
