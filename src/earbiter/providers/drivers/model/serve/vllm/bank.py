"""providers/drivers/model/serve/vllm/bank: the vLLM development endpoints the driver calls."""

from enum import StrEnum


##### BANK #####
class VllmPath(StrEnum):
    """vLLM's sleep-mode endpoints (VLLM_SERVER_DEV_MODE=1, --enable-sleep-mode). Level 1: weights to host RAM, KV
    dropped; level 2 corrupts AWQ weights on reload (measured 2026-12-02) and is never used."""

    IS_SLEEPING = "/is_sleeping"
    SLEEP = "/sleep?level=1"
    WAKE = "/wake_up"
