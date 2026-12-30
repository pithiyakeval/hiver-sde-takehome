"""Bedrock Converse through the same chat contract used by the local model."""

import json
import time
from typing import Any

from src.generation.errors import ProviderError, TruncatedOutputError
from src.generation.openai_compatible_provider import OpenAICompatibleProvider


class BedrockConverseChatClient:
    def __init__(self, region: str, timeout_seconds: float, client: Any = None):
        self.region = region
        if client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as exc:
                raise ProviderError("Bedrock requires boto3 and botocore") from exc
            # SDK credential chain supports instance roles; no access keys are stored here.
            client = boto3.client(
                "bedrock-runtime", region_name=region,
                config=Config(connect_timeout=timeout_seconds, read_timeout=timeout_seconds,
                              retries={"total_max_attempts": 1, "mode": "standard"}),
            )
        self.client = client
        self.last_usage: dict[str, int] | None = None
        self.last_latency_ms: int | None = None
        self.last_stop_reason: str | None = None

    def chat(self, *, model: str, messages: list[dict], format: Any = None, options: dict | None = None):
        if not model or not messages:
            raise ProviderError("Bedrock model and messages are required")
        system = []
        turns = []
        for message in messages:
            role, content = message.get("role"), message.get("content")
            if role not in {"system", "user", "assistant"} or not isinstance(content, str) or not content:
                raise ProviderError("Invalid Bedrock chat message")
            if role == "system":
                system.append({"text": content})
            else:
                turns.append({"role": role, "content": [{"text": content}]})
        if not turns:
            raise ProviderError("Bedrock requires a conversation turn")
        tokens = int((options or {}).get("num_predict", 320))
        if not 1 <= tokens <= 320:
            raise ProviderError("Bedrock output token budget is invalid")
        request = {"modelId": model, "messages": turns, "inferenceConfig": {"maxTokens": tokens}}
        if system:
            request["system"] = system
        if len(json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 8192:
            raise ProviderError("Bedrock input budget exceeded")
        # The caller validates the JSON schema. Converse JSON constraints vary by model.
        started = time.perf_counter()
        try:
            response = self.client.converse(**request)
        except Exception as exc:
            raise ProviderError("Bedrock inference unavailable") from exc
        self.last_latency_ms = round((time.perf_counter() - started) * 1000)
        self.last_stop_reason = response.get("stopReason")
        usage = response.get("usage", {})
        self.last_usage = {key: int(usage[key]) for key in ("inputTokens", "outputTokens", "totalTokens") if key in usage}
        if self.last_stop_reason == "max_tokens":
            raise TruncatedOutputError("Model output was truncated at the token limit")
        try:
            if self.last_stop_reason != "end_turn":
                raise ValueError("incomplete response")
            blocks = response["output"]["message"]["content"]
            content = "\n".join(block["text"] for block in blocks if isinstance(block.get("text"), str)).strip()
            if not content:
                raise ValueError("empty text")
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ProviderError("Bedrock returned an unusable response") from exc
        return {"message": {"content": content}}


class BedrockProvider(OpenAICompatibleProvider):
    """Structured generation with downstream schema and claim validation."""

