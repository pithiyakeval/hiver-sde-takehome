"""API contract test that runs without a model service or retrieval corpus."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from unittest.mock import Mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
import app.db.models  # noqa: F401
from app.db.session import get_db
from app.main import app
from app.auth import Operator, get_operator
from app.container import get_support_service
from types import SimpleNamespace
from src.escalation.policy import EscalationDecision
from src.generation.models import RetrievedExample
from src.pipeline.agent import AgentResult, AgentTiming


class StubAgent:
    def handle(self, customer_message: str) -> AgentResult:
        escalate = "missing" in customer_message.lower()
        return AgentResult(
            customer_message=customer_message,
            intent="delivered_not_received" if escalate else "order_status",
            intent_confidence=0.96,
            classification_reason="Controlled integration fixture",
            retrieved_examples=[RetrievedExample(
                customer_text="Where is my order?",
                historical_response="Please check your order details.",
                similarity=0.72,
            )],
            draft_response="Please check your order details or contact support.",
            generation_model="ControlledFixture",
            grounded=True,
            escalation=EscalationDecision(escalate, "Human verification needed." if escalate else "Ready for review.", "verification" if escalate else "none"),
            timing=AgentTiming(4.0, 3.0, 2.0, 1.0, 10.0),
        )


class ApiWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp.name) / 'cases.db'}")
        Base.metadata.create_all(self.engine)

        def database():
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_db] = database
        self.agent_patch = patch("app.container.get_ai_agent", return_value=StubAgent())
        self.agent_patch.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.agent_patch.stop()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp.cleanup()

    def test_analysis_review_audit_and_resolution(self):
        result = self.client.post("/api/v1/support/analyze", json={"customer_message": "Where is my order?"})
        self.assertEqual(result.status_code, 200, result.text)
        case = result.json()
        self.assertEqual(case["status"], "READY_FOR_REVIEW")
        self.assertEqual(len(case["retrieved_cases"]), 1)
        case_id = case["case_id"]

        self.assertEqual(len(self.client.get("/api/v1/support/cases").json()), 1)
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case_id}/approve").json()["status"], "AUTO_HANDLED")
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case_id}/resolve").json()["status"], "RESOLVED")
        events = self.client.get(f"/api/v1/support/cases/{case_id}/events").json()
        self.assertEqual([item["event_type"] for item in events], ["CASE_CREATED", "CASE_APPROVED", "CASE_RESOLVED"])

    def test_escalated_case_cannot_be_approved(self):
        case = self.client.post("/api/v1/support/analyze", json={"customer_message": "My order is missing"}).json()
        self.assertEqual(case["status"], "ESCALATED")
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case['case_id']}/approve").status_code, 409)

    def test_draft_revision_is_persisted_and_stale_review_is_rejected(self):
        first = self.client.post("/api/v1/support/analyze", json={"customer_message": "Where is my order?"}).json()
        case_id = first["case_id"]
        self.assertEqual(first["draft_revision"], 1)
        edited = self.client.patch(f"/api/v1/support/cases/{case_id}/draft", json={"draft_response": "Please check the order details in your account.", "expected_revision": 1})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["draft_revision"], 2)
        self.assertEqual(self.client.get(f"/api/v1/support/cases/{case_id}").json()["draft_response"], "Please check the order details in your account.")
        self.assertEqual(self.client.patch(f"/api/v1/support/cases/{case_id}/draft", json={"draft_response": "stale", "expected_revision": 1}).status_code, 409)
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case_id}/approve", json={"expected_revision": 1}).status_code, 409)
        approved = self.client.post(f"/api/v1/support/cases/{case_id}/approve", json={"expected_revision": 2})
        self.assertEqual(approved.status_code, 200, approved.text)
        events = self.client.get(f"/api/v1/support/cases/{case_id}/events").json()
        self.assertEqual([item["event_type"] for item in events], ["CASE_CREATED", "DRAFT_EDITED", "CASE_APPROVED"])

    def test_diagnostics_reports_dependencies(self):
        corpus = Path(self.temp.name) / "corpus.csv"
        corpus.write_text("conversation_id,customer_text,amazonhelp_text\n1,a,b\n", encoding="utf-8")
        response = Mock()
        response.json.return_value = {"models": [{"name": "ministral-3:3b"}]}
        with patch("app.api.routes.system.engine", self.engine), patch("app.api.routes.system.httpx.get", return_value=response), patch.dict("os.environ", {"RETRIEVAL_DATA_PATH": str(corpus)}):
            result = self.client.get("/api/v1/system/diagnostics")
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["ready"])
        self.assertEqual(result.json()["database"], "ok")

    def test_request_id_is_returned(self):
        result = self.client.get("/health", headers={"X-Request-ID": "integration-trace-1"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["X-Request-ID"], "integration-trace-1")

    def test_workspace_isolation_and_named_actor(self):
        app.dependency_overrides[get_operator] = lambda: Operator("alice", "alpha")
        first = self.client.post("/api/v1/support/analyze", json={"customer_message": "Where is my order?"}).json()
        case_id = first["case_id"]
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case_id}/approve").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/support/cases/{case_id}/events").json()[1]["actor"], "alice")
        app.dependency_overrides[get_operator] = lambda: Operator("bob", "beta")
        self.assertEqual(self.client.get("/api/v1/support/cases").json(), [])
        self.assertEqual(self.client.get(f"/api/v1/support/cases/{case_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/support/cases/{case_id}/events").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case_id}/resolve").status_code, 404)

    def test_case_list_pagination_and_filter(self):
        for message in ("One order", "Second order", "Missing order"):
            self.client.post("/api/v1/support/analyze", json={"customer_message": message})
        self.assertEqual(len(self.client.get("/api/v1/support/cases?limit=2").json()), 2)
        self.assertEqual(len(self.client.get("/api/v1/support/cases?limit=2&offset=2").json()), 1)
        self.assertEqual(len(self.client.get("/api/v1/support/cases?status=ESCALATED").json()), 1)
        self.assertEqual(self.client.get("/api/v1/support/cases?limit=101").status_code, 422)

    def test_overview_uses_persisted_workspace_data(self):
        app.dependency_overrides[get_operator] = lambda: Operator("alice", "alpha")
        empty = self.client.get("/api/v1/support/overview").json()
        self.assertEqual(empty["total_cases"], 0)
        self.assertIsNone(empty["escalation_rate"])
        self.client.post("/api/v1/support/analyze", json={"customer_message": "Where is my order?"})
        self.client.post("/api/v1/support/analyze", json={"customer_message": "My order is missing"})
        summary = self.client.get("/api/v1/support/overview").json()
        self.assertEqual(summary["total_cases"], 2)
        self.assertEqual(summary["status_counts"]["ESCALATED"], 1)
        self.assertEqual(summary["escalation_rate"], 0.5)
        self.assertEqual(summary["average_response_ms"], 10.0)
        app.dependency_overrides[get_operator] = lambda: Operator("bob", "beta")
        self.assertEqual(self.client.get("/api/v1/support/overview").json()["total_cases"], 0)

    def test_analysis_idempotency_key_returns_same_case(self):
        headers = {"Idempotency-Key": "request-2026-unique-001"}
        message = {"customer_message": "Where is my order?"}
        first = self.client.post("/api/v1/support/analyze", json=message, headers=headers)
        second = self.client.post("/api/v1/support/analyze", json=message, headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["case_id"], second.json()["case_id"])
        self.assertEqual(self.client.get("/api/v1/support/overview").json()["total_cases"], 1)
        conflict = self.client.post("/api/v1/support/analyze", json={"customer_message": "Different order"}, headers=headers)
        self.assertEqual(conflict.status_code, 409)

    def test_viewer_cannot_analyze_or_change_case(self):
        app.dependency_overrides[get_operator] = lambda: Operator("alice", "alpha", "reviewer")
        case = self.client.post("/api/v1/support/analyze", json={"customer_message": "Where is my order?"}).json()
        app.dependency_overrides[get_operator] = lambda: Operator("bob", "alpha", "viewer")
        self.assertEqual(self.client.get(f"/api/v1/support/cases/{case['case_id']}").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/support/analyze", json={"customer_message": "Another order"}).status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/support/cases/{case['case_id']}/approve").status_code, 403)

    def test_failed_analysis_releases_idempotency_reservation(self):
        def fail(_request, idempotency_key=None):
            raise RuntimeError("synthetic failure")
        app.dependency_overrides[get_support_service] = lambda: SimpleNamespace(analyze=fail)
        headers = {"Idempotency-Key": "retry-after-failure-001"}
        payload = {"customer_message": "Where is my order?"}
        with self.assertRaises(RuntimeError):
            self.client.post("/api/v1/support/analyze", json=payload, headers=headers)
        app.dependency_overrides.pop(get_support_service)
        retry = self.client.post("/api/v1/support/analyze", json=payload, headers=headers)
        self.assertEqual(retry.status_code, 200, retry.text)


if __name__ == "__main__":
    unittest.main()
