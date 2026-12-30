from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.auth import Operator
from app.rate_limit import _calls, check_analysis_rate_limit


def test_analysis_rate_limit_is_per_operator_and_window():
    _calls.clear()
    settings = SimpleNamespace(environment="production", analysis_rate_limit_per_minute=2)
    with patch("app.rate_limit.get_settings", return_value=settings), patch("app.rate_limit.monotonic", side_effect=[1.0, 2.0, 3.0, 3.0, 65.0]):
        check_analysis_rate_limit(Operator("alice", "alpha"))
        check_analysis_rate_limit(Operator("alice", "alpha"))
        with pytest.raises(HTTPException) as error:
            check_analysis_rate_limit(Operator("alice", "alpha"))
        assert error.value.status_code == 429
        check_analysis_rate_limit(Operator("bob", "alpha"))
        check_analysis_rate_limit(Operator("alice", "alpha"))
    _calls.clear()
