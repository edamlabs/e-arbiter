"""providers/drivers/model/kv/kvcached/bank: the statements the driver runs inside an engine's container.

kvcached's control API reads and publishes its ledger in the engine's /dev/shm; running it inside the engine's own
container keeps the arbiter free of kvcached and torch, and of a second ledger protocol. Arguments ride in argv, never
in the statement."""

from enum import StrEnum
from typing import Final

### the interpreter inside the engine's image, and the status a published limit answers with.
PYTHON: Final[str] = "python3"
ACCEPTED: Final[str] = "accepted"
### kvcached's "no limit": the largest unsigned 64-bit value.
UNLIMITED: Final[int] = 2**64 - 1


##### BANK #####
class KvcachedStatement(StrEnum):
    """Python run as `python3 -c <statement> <instance> [<bytes>]`; each prints one JSON line."""

    USAGE = (
        "import json, sys\n"
        "from kvcached.control import get_instance_memory_limit\n"
        "gpus = get_instance_memory_limit(sys.argv[1])['gpus']\n"
        "print(json.dumps({'charged': sum(g['charged_bytes'] for g in gpus), 'limit': min(g['limit_bytes'] for g in gpus)}))"
    )
    LIMIT = (
        "import json, sys\n"
        "from kvcached.control import set_instance_memory_limit\n"
        "result = set_instance_memory_limit(int(sys.argv[2]), instance_name=sys.argv[1])\n"
        "print(json.dumps({'status': result['status']}))"
    )
