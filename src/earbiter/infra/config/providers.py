"""infra/config/providers: the edges of the providers."""

from pathlib import Path

from pydantic import PositiveFloat

from earbiter.infra.config.base import BaseSettings


##### SETTINGS #####
class ProviderSettings(BaseSettings):
    """VLLM_TIMEOUT bounds one sleep or wake call, in seconds: a level-1 sleep of a 26B model took 6.6 s. DOCKER_SOCKET
    is the Docker Engine the gate forwards to. SABLIER_URL is Sablier's base URL, whose sessions the snapshot shows
    (none: no session is shown); SABLIER_TIMEOUT bounds one read of it."""

    VLLM_TIMEOUT: PositiveFloat = 120.0
    DOCKER_SOCKET: Path = Path("/var/run/docker.sock")
    SABLIER_URL: str | None = None
    SABLIER_TIMEOUT: PositiveFloat = 5.0
