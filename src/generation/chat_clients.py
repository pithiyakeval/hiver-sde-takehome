"""Bounded chat clients shared by classification and response generation."""

from threading import BoundedSemaphore
from typing import Any

import httpx

from src.generation.errors import ProviderError


class BoundedChatClient:
    def __init__(self, client: Any, concurrency: int, timeout_seconds: float):
        self.client = client
        self.semaphore = BoundedSemaphore(concurrency)
        self.timeout_seconds = timeout_seconds

    def chat(self, **kwargs):
        if not self.semaphore.acquire(timeout=self.timeout_seconds):
            raise ProviderError("Model concurrency limit reached")
        try:
            return self.client.chat(**kwargs)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("Model inference unavailable") from exc
        finally:
            self.semaphore.release()


class OpenAICompatibleChatClient:
    def __init__(self, base_url: str, api_key: str, timeout_seconds: float, json_mode: bool = True):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.json_mode = json_mode

    def chat(self, *, model: str, messages: list[dict], format: str | None = None, options: dict | None = None):
        payload: dict = {"model": model, "messages": messages, "temperature": (options or {}).get("temperature", 0.1), "max_tokens": (options or {}).get("num_predict", 96)}
        if format == "json" and self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ProviderError("Model returned empty content")
            return {"message": {"content": content}}
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Hosted model returned an unusable response") from exc
