from src.generation.config import GenerationConfig
from src.generation.ollama_provider import OllamaProvider


def test_ollama_provider_uses_configuration():
    config = GenerationConfig(
        model="test-model",
        host="http://localhost:11434",
        temperature=0.2,
        max_tokens=64,
    )

    provider = OllamaProvider(config)

    assert provider.config.model == "test-model"
    assert provider.config.host == "http://localhost:11434"
    assert provider.config.temperature == 0.2
    assert provider.config.max_tokens == 64

def test_listen_address_becomes_a_connectable_client_address(monkeypatch):
    from app.config import Settings
    from src.generation.config import GenerationConfig, client_host

    assert client_host("0.0.0.0") == "http://127.0.0.1:11434"
    assert client_host("http://0.0.0.0:9999/") == "http://127.0.0.1:9999"
    assert client_host("[::]:11434") == "http://127.0.0.1:11434"
    assert client_host("https://models.example.com") == "https://models.example.com"
    assert client_host("gpu-box:11434") == "http://gpu-box:11434"
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0")
    assert GenerationConfig.from_environment().host == "http://127.0.0.1:11434"
    assert Settings(_env_file=None).ollama_host == "http://127.0.0.1:11434"
