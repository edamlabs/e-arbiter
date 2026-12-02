"""providers/drivers/store/intent/file/bank: the names the intent store lays out on disk."""

from enum import StrEnum


##### BANK #####
class IntentPath(StrEnum):
    """The lead's lock file and the folder of asks, under the state directory."""

    LEAD = "lead.lock"
    ASKS = "asks"
