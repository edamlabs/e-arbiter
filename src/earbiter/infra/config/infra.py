"""infra/config/infra: the process environment the logger reads — e-arbiter's own home, without common's crypto."""

from enum import StrEnum


##### TYPES #####
class Env(StrEnum):
    """Where the process runs: prod logs JSON, dev and local log text."""

    PROD = "prod"
    DEV = "dev"
    LOCAL = "local"
