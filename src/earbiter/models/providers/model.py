"""models/providers/model: what the model providers report — an elastic KV pool's charge and limit."""

from dataclasses import dataclass


##### MODELS #####
@dataclass(frozen=True, slots=True)
class KvUsage:
    """An elastic KV pool: the bytes it holds now and the cap it may grow to (None when uncapped)."""

    charged: int
    limit: int | None
