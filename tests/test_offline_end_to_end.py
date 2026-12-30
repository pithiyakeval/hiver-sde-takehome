"""Exercise the real pipeline and persistence with fictional data only."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.container import get_ai_agent
from app.main import app


def test_synthetic_retrieval_draft_escalation_and_human_review():
    settings = Settings(demo_mode=True, environment="test")
    get_ai_agent.cache_clear()
    try:
        with patch("app.container.get_settings", return_value=settings), TestClient(app) as client:
            low_risk = client.post(
                "/api/v1/support/analyze",
                json={"customer_message": "Where can I see the latest status of my fictional order?"},
                headers={"Idempotency-Key": "offline-order-status-001"},
            )
            assert low_risk.status_code == 200, low_risk.text
            result = low_risk.json()
            assert result["retrieved_cases"]
            assert result["generation_model"]
            assert result["workflow"]["decision"] in {"DRAFT_READY", "HUMAN_REVIEW", "NEEDS_CLARIFICATION"}
            assert result["workflow"]["stages"][-1]["name"] == "final_gate"
            stored = client.get(f"/api/v1/support/cases/{result['case_id']}")
            assert stored.status_code == 200
            assert stored.json()["workflow"] == result["workflow"]
            assert "refunded" not in result["draft_response"].lower()
            assert "checked your order" not in result["draft_response"].lower()
            assert result["status"] in {"READY_FOR_REVIEW", "ESCALATED"}
            duplicate = client.post(
                "/api/v1/support/analyze",
                json={"customer_message": "Where can I see the latest status of my fictional order?"},
                headers={"Idempotency-Key": "offline-order-status-001"},
            )
            assert duplicate.json()["case_id"] == result["case_id"]
            if result["status"] == "READY_FOR_REVIEW":
                approved = client.post(f"/api/v1/support/cases/{result['case_id']}/approve")
                assert approved.status_code == 200
                assert approved.json()["status"] == "AUTO_HANDLED"
            resolved = client.post(f"/api/v1/support/cases/{result['case_id']}/resolve")
            assert resolved.status_code == 200
            events = client.get(f"/api/v1/support/cases/{result['case_id']}/events").json()
            assert events[0]["event_type"] == "CASE_CREATED"
            assert events[-1]["event_type"] == "CASE_RESOLVED"

            high_risk = client.post(
                "/api/v1/support/analyze",
                json={"customer_message": "My fictional delivery says delivered, but I did not receive it."},
                headers={"Idempotency-Key": "offline-missing-delivery-001"},
            )
            assert high_risk.status_code == 200, high_risk.text
            assert high_risk.json()["escalation"]["should_escalate"] is True
            assert high_risk.json()["status"] == "ESCALATED"
            assert high_risk.json()["workflow"]["decision"] == "HUMAN_REVIEW"

            account = client.post(
                "/api/v1/support/analyze",
                json={"customer_message": "I cannot sign in to my sample account."},
                headers={"Idempotency-Key": "offline-account-exact-001"},
            )
            assert account.status_code == 200, account.text
            assert account.json()["workflow"]["decision"] == "HUMAN_REVIEW"
            assert max(item["similarity"] for item in account.json()["retrieved_cases"]) <= 1.0
            account_id = account.json()["case_id"]
            followup = client.post(
                f"/api/v1/support/cases/{account_id}/turns",
                json={"customer_message": "I already tried account recovery but still cannot sign in.", "expected_revision": 1},
                headers={"Idempotency-Key": "offline-account-followup-001"},
            )
            assert followup.status_code == 200, followup.text
            assert followup.json()["case_id"] == account_id
            assert followup.json()["draft_revision"] == 2
            assert "after trying account recovery" in followup.json()["draft_response"].lower()
            assert "have you tried" not in followup.json()["draft_response"].lower()
            messages = client.get(f"/api/v1/support/cases/{account_id}/messages").json()
            assert [item["kind"] for item in messages] == ["CUSTOMER", "AGENT_DRAFT", "CUSTOMER", "AGENT_DRAFT"]
            assert all(item["provenance"] for item in messages)
            duplicate = client.post(
                f"/api/v1/support/cases/{account_id}/turns",
                json={"customer_message": "I already tried account recovery but still cannot sign in.", "expected_revision": 1},
                headers={"Idempotency-Key": "offline-account-followup-001"},
            )
            assert duplicate.status_code == 200
            assert duplicate.json()["draft_revision"] == 2
            assert len(client.get(f"/api/v1/support/cases/{account_id}/messages").json()) == 4
            assert client.post(f"/api/v1/support/cases/{account_id}/approve", json={"expected_revision": 1}).status_code == 409
    finally:
        get_ai_agent.cache_clear()
