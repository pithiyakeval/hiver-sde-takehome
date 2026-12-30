from unittest.mock import Mock

import pytest

from scripts.v5_bedrock_smoke import MAX_ATTEMPTS, build_request, reserve_attempt, run
from scripts.v5_smoke import frozen_inputs


def test_guard_reserves_before_sdk_call_and_never_retries(tmp_path):
    identity = Mock()
    identity.get_caller_identity.return_value = {"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/hiver-bedrock-smoke"}
    sdk = Mock()
    sdk.converse.side_effect = TimeoutError("private endpoint")
    result = run(client=sdk, identity_client=identity, ledger=tmp_path / "attempts.db", output=tmp_path / "result.json")
    assert len(result["results"]) == 1
    assert result["results"][0]["error_type"] == "TimeoutError"
    assert sdk.converse.call_count == 1
    with pytest.raises(RuntimeError, match="already attempted"):
        run(client=sdk, identity_client=identity, ledger=tmp_path / "attempts.db", output=tmp_path / "result.json")
    assert sdk.converse.call_count == 1


def test_guard_caps_total_attempts_even_when_cases_differ(tmp_path):
    digest, cases = frozen_inputs()
    ledger = tmp_path / "attempts.db"
    for i in range(MAX_ATTEMPTS):
        reserve_attempt(ledger, digest, f"synthetic-{i}")
    with pytest.raises(RuntimeError, match="exhausted"):
        reserve_attempt(ledger, digest, "extra")


def test_guard_rejects_root_and_oversized_request_before_sdk_call(tmp_path):
    identity = Mock()
    identity.get_caller_identity.return_value = {"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:root"}
    sdk = Mock()
    with pytest.raises(RuntimeError, match="non-root"):
        run(client=sdk, identity_client=identity, ledger=tmp_path / "attempts.db", output=tmp_path / "result.json")
    sdk.converse.assert_not_called()
    with pytest.raises(RuntimeError, match="8192"):
        build_request("x" * 8192)
