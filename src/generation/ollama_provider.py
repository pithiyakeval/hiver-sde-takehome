import ollama

from src.generation.config import GenerationConfig
from src.generation.provider import LLMProvider


class OllamaProvider(LLMProvider):
    """LLM provider backed by a local Ollama model."""

    structured = True

    def __init__(
        self,
        config: GenerationConfig | None = None,
        client=None,
    ) -> None:
        self.config = config or GenerationConfig.from_environment()
        self.client = client or ollama.Client(host=self.config.host)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        response = self.client.chat(
            model=self.config.model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            options={
                "temperature": self.config.temperature,
                "num_predict": self.config.max_tokens,
            },
        )

        return response["message"]["content"]

    def generate_json(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        response = self.client.chat(
            model=self.config.model,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            format=schema,
            options={"temperature": self.config.temperature, "num_predict": self.config.max_tokens},
        )
        return response["message"]["content"]
