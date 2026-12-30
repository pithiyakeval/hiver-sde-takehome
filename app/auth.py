"""Small named-operator token boundary for the private portfolio workspace."""

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request

from app.config import get_settings


@dataclass(frozen=True)
class Operator:
    id: str
    workspace_id: str
    role: str = "reviewer"


def get_operator(request: Request) -> Operator:
    configured = get_settings().operator_keys_json
    if not configured:
        return Operator("local-demo", "demo")
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Operator token required")
    digest = hashlib.sha256(authorization[7:].encode("utf-8")).hexdigest()
    for item in json.loads(configured):
        if hmac.compare_digest(digest, item["sha256"]):
            if item.get("not_after") and datetime.fromisoformat(item["not_after"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
                break
            return Operator(item["id"], item["workspace_id"], item.get("role", "reviewer"))
    raise HTTPException(401, "Invalid operator token")


def require_reviewer(operator: Operator = Depends(get_operator)) -> Operator:
    if operator.role not in {"reviewer", "admin"}:
        raise HTTPException(403, "Review permission required")
    return operator
