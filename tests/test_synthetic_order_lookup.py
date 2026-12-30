"""Fictional verified facts require an explicit reference and demo scope."""

from src.knowledge.synthetic_orders import SyntheticOrderLookup


def test_order_lookup_requires_demo_scope_and_exact_reference():
    lookup = SyntheticOrderLookup(enabled=True)
    assert lookup.lookup("demo", "Where is SYN-1001?")[0].status == "processing"
    assert lookup.lookup("demo", "Where is order 1001?") == []
    assert lookup.lookup("other-workspace", "Where is SYN-1001?") == []
    assert SyntheticOrderLookup(enabled=False).lookup("demo", "Where is SYN-1001?") == []


def test_order_fact_is_labelled_and_never_copied_into_a_customer_draft(monkeypatch):
    from app.config import Settings
    from app.container import get_ai_agent

    monkeypatch.setattr("app.container.get_settings", lambda: Settings(demo_mode=True, environment="test"))
    get_ai_agent.cache_clear()
    try:
        result = get_ai_agent().handle("Where can I see the status of SYN-1001?", workspace_id="demo")
        assert result.workflow is not None
        assert result.workflow.verified_facts == ["Synthetic order SYN-1001: processing; Order created in the synthetic fixture"]
        assert any(item.source_type == "verified_synthetic_order" and item.version == "1" for item in result.workflow.evidence)
        assert "processing" not in result.draft_response.lower()
        hidden = get_ai_agent().handle("Where can I see the status of SYN-1001?", workspace_id="other-workspace")
        assert hidden.workflow is not None and hidden.workflow.verified_facts == []
    finally:
        get_ai_agent.cache_clear()
