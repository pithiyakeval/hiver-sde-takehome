from abc import ABC, abstractmethod


class LLMProvider(ABC):
    """Abstract interface for an LLM used by the support agent."""

    # Providers that can return JSON for a schema set this and implement generate_json.
    structured = False

    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a customer-facing response."""
        raise NotImplementedError

    def generate_json(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        """Generate JSON intended to match ``schema``. The caller must still validate it."""
        raise NotImplementedError
