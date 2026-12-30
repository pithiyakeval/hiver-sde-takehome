import hashlib
import json
from unittest.mock import patch

import pytest
from fastapi import HTTPException, Request

from app.auth import get_operator
from app.config import Settings


def request_with_token(token: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [(b"authorization", f"Bearer {token}".encode())]})


def test_operator_token_rotation_overlap_and_expiry():
    items = [
        {"id": "alice", "workspace_id": "alpha", "role": "reviewer", "sha256": hashlib.sha256(b"old-test-token").hexdigest(), "not_after": "2000-01-01T00:00:00Z"},
        {"id": "alice", "workspace_id": "alpha", "role": "reviewer", "sha256": hashlib.sha256(b"new-test-token").hexdigest(), "not_after": "2999-01-01T00:00:00Z"},
    ]
    settings = Settings(operator_keys_json=json.dumps(items), environment="test")
    with patch("app.auth.get_settings", return_value=settings):
        assert get_operator(request_with_token("new-test-token")).id == "alice"
        with pytest.raises(HTTPException) as expired:
            get_operator(request_with_token("old-test-token"))
        assert expired.value.status_code == 401
