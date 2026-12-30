from unittest.mock import patch

from app.config import Settings
from app.container import get_ai_agent


def test_synthetic_demo_analyzes_without_ollama(monkeypatch):
    monkeypatch.delenv("RETRIEVAL_DATA_PATH", raising=False)
    settings = Settings(environment="test", demo_mode=True)
    get_ai_agent.cache_clear()
    try:
        with patch("app.container.get_settings", return_value=settings):
            agent = get_ai_agent()
            result = agent.handle("Where can I see the latest status of my fictional order?")
            freeform = agent.classifier.predict("A different fictional question about my order")
        assert result.intent == "order_status"
        assert result.intent_confidence == 1.0
        assert "synthetic fixture" in result.classification_reason.lower()
        assert result.draft_response
        assert result.escalation.should_escalate is False
        assert result.generation_model == "DeterministicResponseGenerator"
        assert "synthetic fixture" not in freeform.reason.lower()
        assert result.generation_model in {"DeterministicResponseGenerator", "MockLLMProvider", "FallbackResponseGenerator"}
    finally:
        get_ai_agent.cache_clear()
