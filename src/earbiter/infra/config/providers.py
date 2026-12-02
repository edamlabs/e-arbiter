"""infra/config/providers: the edges of the providers."""

from pydantic import PositiveFloat

from earbiter.infra.config.base import BaseSettings


##### SETTINGS #####
class ProviderSettings(BaseSettings):
    """VLLM_TIMEOUT bounds one sleep or wake call, in seconds: a level-1 sleep of a 26B model took 6.6 s."""

    VLLM_TIMEOUT: PositiveFloat = 120.0
