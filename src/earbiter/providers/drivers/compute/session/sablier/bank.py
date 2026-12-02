"""providers/drivers/compute/session/sablier/bank: where Sablier publishes its sessions, and the words it uses."""

from enum import StrEnum


##### BANK #####
class SablierPath(StrEnum):
    """Sablier's Prometheus endpoint: reading it never renews a session."""

    METRICS = "/metrics"


class SablierMetric(StrEnum):
    """The gauge of each live session's expiry, and the label naming its instance."""

    EXPIRES = "sablier_session_expires_at_timestamp_seconds"
    INSTANCE = "instance"
