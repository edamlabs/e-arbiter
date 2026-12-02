"""providers/drivers/store/snapshot/file/bank: the names and modes the snapshot takes on disk."""

from enum import IntEnum, StrEnum


##### BANK #####
class SnapshotPath(StrEnum):
    """The published snapshot, and the file it is written to before it replaces it."""

    STATE = "state.json"
    TEMP = ".state.json.tmp"


class SnapshotMode(IntEnum):
    """Readable by every user of the host: a watcher runs unprivileged beside a root daemon."""

    FILE = 0o644
