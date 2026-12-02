"""infra/settings: the one `Settings` — every cluster of `infra/config`, read once. Only the composition root reads it."""

from earbiter.infra.config.logic import LogicSettings
from earbiter.infra.config.providers import ProviderSettings


##### SETTINGS #####
class Settings(LogicSettings, ProviderSettings):
    """Every cluster, one contract."""
