from src.generation.provider import LLMProvider


class OpenAICompatibleProvider(LLMProvider):
    structured = True

    def __init__(self, client, model: str, max_tokens: int):
        self.client = client
        self.model = model
        self.max_tokens = max_tokens

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            options={"temperature": 0.1, "num_predict": self.max_tokens},
        )
        return response["message"]["content"]

    def generate_json(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            format="json",
            options={"temperature": 0.1, "num_predict": self.max_tokens},
        )
        return response["message"]["content"]
