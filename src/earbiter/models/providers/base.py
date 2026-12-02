"""models/providers/base: what every provider declares about itself."""

from dataclasses import dataclass
from enum import StrEnum, auto


##### ENUMS #####
class Nature(StrEnum):
    """Where a provider's work happens: outside the process (driver) or inside it (adapter)."""

    DRIVER = auto()
    ADAPTER = auto()


##### MODELS #####
@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """A provider's identity: its name, its nature, and the capability it serves."""

    name: str
    nature: Nature
    capability: str
