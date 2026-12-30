"""Small per-process guard for the single-worker portfolio deployment."""

from collections import deque
from threading import Lock
from time import monotonic

from fastapi import Depends, HTTPException

from app.auth import Operator, get_operator
from app.config import get_settings

_lock = Lock()
_calls: dict[tuple[str, str], deque[float]] = {}


def check_analysis_rate_limit(operator: Operator = Depends(get_operator)) -> None:
    settings = get_settings()
    if settings.environment != "production":
        return
    now = monotonic()
    key = (operator.workspace_id, operator.id)
    with _lock:
        recent = _calls.setdefault(key, deque())
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= settings.analysis_rate_limit_per_minute:
            raise HTTPException(429, "Analysis rate limit exceeded", headers={"Retry-After": "60"})
        recent.append(now)
