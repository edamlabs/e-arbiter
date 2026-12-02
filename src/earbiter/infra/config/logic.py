"""infra/config/logic: the arbiter's knobs — how labels are read and how much of each card stays free."""

from pathlib import Path

from pydantic import ByteSize, Field, PositiveFloat

from earbiter.infra.config.base import BaseSettings


##### SETTINGS #####
class LogicSettings(BaseSettings):
    """ARBITER_PREFIX names the label namespace; ARBITER_MARGIN stays free on every card beside what tenants declare;
    ARBITER_TOLERANCE is the KV-limit change below which nothing is republished; ARBITER_TICK paces the loop, in seconds; ARBITER_STATE is the directory every arbiter process of the host shares
    (the lead's lock and the asks), and ARBITER_ADMIT_TIMEOUT how long an ask lives. ARBITER_GATE is the Unix socket the daemon serves the Docker API on, for
    a scale-to-zero keeper (Sablier) to start tenants through: none, no gate."""

    ARBITER_PREFIX: str = "arbiter."
    ARBITER_MARGIN: ByteSize = ByteSize(512 * 2**20)
    ARBITER_TOLERANCE: ByteSize = ByteSize(128 * 2**20)
    ARBITER_TICK: PositiveFloat = 2.0
    ARBITER_ADMIT_TIMEOUT: PositiveFloat = 900.0
    ARBITER_GATE: Path | None = None
    ARBITER_STATE: Path = Field(default_factory=lambda: Path.home() / ".local" / "state" / "e-arbiter")
