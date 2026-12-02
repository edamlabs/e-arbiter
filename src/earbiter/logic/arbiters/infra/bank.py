"""logic/arbiters/infra/bank: the labels a container declares its GPU share with, under the configured prefix."""

from enum import StrEnum


##### BANK #####
class LabelKey(StrEnum):
    """A label's key after the prefix (`arbiter.` by default): `arbiter.class: elastic`, `arbiter.request: 19GiB`."""

    CLASS = "class"
    REQUEST = "request"
    PRIORITY = "priority"
    GPU = "gpu"
    YIELDS = "elastic"
    NEEDS = "needs"
    URL = "url"
    KV = "kv"


class LabelSeparator(StrEnum):
    """How a label lists several names: `arbiter.needs: vllm,embed`."""

    NEEDS = ","
