"""Real stage transitions for requests that are still running.

Held in this process only. It is a display aid: the persisted workflow record is
the source of truth, and a multi-worker deployment would need a shared store.
"""

from collections import OrderedDict
from threading import Lock
from time import monotonic
from typing import Callable

from src.pipeline.workflow import STAGE_ORDER

_TTL_SECONDS = 600
_LIMIT = 500
_lock = Lock()
_runs: "OrderedDict[tuple[str, str], tuple[float, dict[str, dict]]]" = OrderedDict()


def start(workspace_id: str, key: str) -> Callable[[str, str, str, float], None]:
    stages = {name: {"name": name, "status": "pending", "outcome": "", "duration_ms": 0.0} for name in STAGE_ORDER}
    with _lock:
        now = monotonic()
        for old in [item for item, (created, _) in _runs.items() if now - created > _TTL_SECONDS]:
            del _runs[old]
        while len(_runs) >= _LIMIT:
            _runs.popitem(last=False)
        _runs[(workspace_id, key)] = (now, stages)

    def listen(name: str, status: str, outcome: str, duration_ms: float) -> None:
        with _lock:
            stages[name] = {"name": name, "status": status, "outcome": outcome, "duration_ms": round(duration_ms, 2)}

    return listen


def read(workspace_id: str, key: str) -> list[dict] | None:
    with _lock:
        run = _runs.get((workspace_id, key))
        return [dict(item) for item in run[1].values()] if run else None
