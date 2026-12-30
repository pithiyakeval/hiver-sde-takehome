from dataclasses import dataclass
import os
from urllib.parse import urlsplit


def client_host(value: str) -> str:
    """Turn an Ollama address into one a client can connect to.

    OLLAMA_HOST is also the server's listen address, so it is often 0.0.0.0.
    That is valid for listening but not for connecting, notably on Windows.
    """
    value = value.strip().rstrip("/")
    parts = urlsplit(value if "://" in value else f"http://{value}")
    host = {"0.0.0.0": "127.0.0.1", "::": "127.0.0.1"}.get(parts.hostname or "", parts.hostname or "127.0.0.1")
    port = parts.port or (11434 if "://" not in value or host != parts.hostname else None)
    host = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{host}{f':{port}' if port else ''}{parts.path}"


@dataclass(frozen=True)
class GenerationConfig:
    model: str = "ministral-3:3b"
    host: str = "http://localhost:11434"
    temperature: float = 0.1
    max_tokens: int = 48

    @classmethod
    def from_environment(cls):
        return cls(
            model=os.getenv("OLLAMA_MODEL", cls.model),
            host=client_host(os.getenv("OLLAMA_HOST", os.getenv("OLLAMA_HOST_URL", cls.host))),
            temperature=float(
                os.getenv("LLM_TEMPERATURE", cls.temperature)
            ),
            max_tokens=int(
                os.getenv("LLM_MAX_TOKENS", cls.max_tokens)
            ),
        )
