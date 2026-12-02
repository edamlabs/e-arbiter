"""providers/drivers/model/kv/kvcached/wires: the JSON lines the banked statements answer with."""

import msgspec


##### WIRES #####
class UsageWire(msgspec.Struct, frozen=True):
    """A pool's charge and limit, in bytes; the limit is kvcached's maximum when uncapped."""

    charged: int
    limit: int


class LimitWire(msgspec.Struct, frozen=True):
    """kvcached's answer to a published limit."""

    status: str
