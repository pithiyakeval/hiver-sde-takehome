from unittest.mock import Mock

import pytest

from app.config import Settings
from app import container
from src.generation.bedrock_provider import BedrockConverseChatClient, BedrockProvider
from src.generation.errors import ProviderError, TruncatedOutputError


def test_bedrock_converse_uses_bounded_request_and_records_usage():
    sdk = Mock()
    sdk.converse.return_value = {
        "stopReason": "end_turn",
        "output": {"message": {"content": [{"text": '{"intent":"order_status"}'}]}},
        "usage": {"inputTokens": 12, "outputTokens": 8, "totalTokens": 20},
    }
    chat = BedrockConverseChatClient("ap-south-1", 5, client=sdk)
    provider = BedrockProvider(chat, "openai.gpt-oss-20b-1:0", 64)
    assert provider.generate_json("Follow policy", "Where is it?", {}) == '{"intent":"order_status"}'
    sdk.converse.assert_called_once_with(
        modelId="openai.gpt-oss-20b-1:0",
        messages=[{"role": "user", "content": [{"text": "Where is it?"}]}],
        system=[{"text": "Follow policy"}],
        inferenceConfig={"maxTokens": 64},
    )
    assert chat.last_usage == {"inputTokens": 12, "outputTokens": 8, "totalTokens": 20}
    assert chat.last_latency_ms is not None


def test_bedrock_unusable_response_and_sdk_failure_are_safe():
    sdk = Mock()
    chat = BedrockConverseChatClient("ap-south-1", 5, client=sdk)
    sdk.converse.return_value = {"stopReason": "end_turn", "output": {"message": {"content": []}}}
    with pytest.raises(ProviderError, match="unusable"):
        chat.chat(model="fixture", messages=[{"role": "user", "content": "hello"}])
    sdk.converse.side_effect = TimeoutError("sensitive endpoint")
    with pytest.raises(ProviderError, match="unavailable") as exc:
        chat.chat(model="fixture", messages=[{"role": "user", "content": "hello"}])
    assert "sensitive endpoint" not in str(exc.value)


def test_bedrock_rejects_bad_message_without_sdk_call():
    sdk = Mock()
    chat = BedrockConverseChatClient("ap-south-1", 5, client=sdk)
    with pytest.raises(ProviderError, match="Invalid"):
        chat.chat(model="fixture", messages=[{"role": "tool", "content": "secret"}])
    sdk.converse.assert_not_called()
    sdk.converse.return_value = {"stopReason": "max_tokens", "output": {"message": {"content": [{"text": "partial"}]}}}
    with pytest.raises(TruncatedOutputError, match="truncated"):
        chat.chat(model="fixture", messages=[{"role": "user", "content": "hello"}])
    sdk.reset_mock()
    with pytest.raises(ProviderError, match="input budget"):
        chat.chat(model="fixture", messages=[{"role": "user", "content": "x" * 8193}])
    sdk.converse.assert_not_called()


def test_bedrock_settings_require_model_and_region():
    settings = Settings(_env_file=None, model_provider="bedrock", demo_mode=False)
    assert settings.aws_region == "ap-south-1"
    with pytest.raises(ValueError, match="BEDROCK_MODEL_ID"):
        Settings(_env_file=None, model_provider="bedrock", bedrock_model_id="")


def test_bedrock_agent_graph_uses_mocked_sdk(monkeypatch):
    sdk = Mock()
    sdk.converse.return_value = {"output": {"message": {"content": [{"text": '{"intent":"order_status","confidence":0.8}'}]}}}
    monkeypatch.setattr(container, "get_settings", lambda: Settings(_env_file=None, demo_mode=False, model_provider="bedrock", retrieval_data_path="demo/synthetic_retrieval.csv"))
    monkeypatch.setattr(container, "BedrockConverseChatClient", lambda region, timeout: BedrockConverseChatClient(region, timeout, client=sdk))
    container.get_ai_agent.cache_clear()
    try:
        agent = container.get_ai_agent()
        assert isinstance(agent.generator.provider, BedrockProvider)
        assert agent.classifier.client.client.client is sdk
    finally:
        container.get_ai_agent.cache_clear()
