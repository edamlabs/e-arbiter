"""logic/arbiters/infra/bank: the labels a container declares its GPU share with, under the configured prefix."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from earbiter.logic.arbiters.arbiter.models import TenantClass

##### CONSTANTS #####
RECENT: Final[int] = 20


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


class ActionKind(StrEnum):
    """A decision's name as a watcher reads it."""

    SET_LIMIT = "set_limit"
    SLEEP = "sleep"
    WAKE = "wake"
    START = "start"
    HOLD = "hold"


@dataclass(frozen=True, slots=True)
class AdmittedBank:
    """Whose starts the arbiter admits for another caller, and how short a container id may be and still name one."""

    CLASSES: frozenset[str]
    PREFIX: int


ADMITTED: Final[AdmittedBank] = AdmittedBank(CLASSES=frozenset({TenantClass.BURST, TenantClass.EXCLUSIVE}), PREFIX=12)
