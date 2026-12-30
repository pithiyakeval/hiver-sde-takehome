"""Conversation persistence, concurrency, isolation and error contracts through the HTTP API."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import Operator, get_operator
from app.config import Settings
from app.container import get_ai_agent
from app.db.base import Base
from app.db.models import AnalysisRequestModel, CaseMessageModel, CaseModel
from app.db.session import get_db
from app.main import app
from app.services import progress
from src.generation.models import RetrievedExample

API = "/api/v1/support"


@pytest.fixture()
def demo(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'cases.db'}", connect_args={"check_same_thread": False, "timeout": 10})
    Base.metadata.create_all(engine)

    def session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    monkeypatch.setattr("app.container.get_settings", lambda: Settings(demo_mode=True, environment="test"))
    get_ai_agent.cache_clear()
    app.dependency_overrides[get_db] = session
    with TestClient(app, raise_server_exceptions=False) as client:
        client.engine = engine
        yield client
    app.dependency_overrides.pop(get_operator, None)
    get_ai_agent.cache_clear()
    engine.dispose()


def analyze(client, message, key="first-message-key"):
    return client.post(f"{API}/analyze", json={"customer_message": message}, headers={"Idempotency-Key": key})


def turn(client, case_id, message, revision, key):
    return client.post(f"{API}/cases/{case_id}/turns", json={"customer_message": message, "expected_revision": revision}, headers={"Idempotency-Key": key})


def count(client, model):
    with Session(client.engine) as db:
        return db.scalar(select(func.count()).select_from(model))


def test_reported_query_succeeds_when_similarity_rounds_above_one(demo, monkeypatch):
    agent = get_ai_agent()
    search = agent.retriever.search

    def rounded(*args, **kwargs):
        rows = search(*args, **kwargs)
        rows.loc[0, "similarity"] = 1.0000000000000002
        return rows

    monkeypatch.setattr(agent.retriever, "search", rounded)
    response = analyze(demo, "I cannot sign in to my sample account.")
    assert response.status_code == 200, response.text
    assert response.json()["retrieved_cases"][0]["similarity"] == 1.0


def test_authorized_synthetic_order_fact_is_separate_from_history(demo):
    response = analyze(demo, "Where can I see the status of SYN-1001?", "synthetic-order-evidence-001")
    assert response.status_code == 200, response.text
    workflow = response.json()["workflow"]
    scoped = [item for item in workflow["evidence"] if item["source_type"] == "verified_synthetic_order"]
    assert len(scoped) == 1
    assert scoped[0]["version"] == "1"
    assert "Fictional order" in scoped[0]["title"]
    assert "processing" not in response.json()["draft_response"].lower()


def test_recorded_approval_is_visible_as_a_case_action_not_a_delivery(demo):
    from app.services.evidence_reader import CaseEvidenceReader
    from app.api.errors import CaseNotFoundError

    first = analyze(demo, "Where can I see the latest status of my fictional order?", "case-action-first-001")
    assert first.status_code == 200
    case_id = first.json()["case_id"]
    approved = demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 1})
    assert approved.status_code == 200
    with Session(demo.engine) as db:
        context = CaseEvidenceReader().read(db, "demo", case_id)
        assert context.customer_turns == ["Where can I see the latest status of my fictional order?"]
        assert any("no delivery is recorded" in item.label for item in context.actions)
        with pytest.raises(CaseNotFoundError):
            CaseEvidenceReader().read(db, "another-workspace", case_id)
    followup = turn(demo, case_id, "The status is still unclear after I checked the order page.", 1, "case-action-followup-001")
    assert followup.status_code == 200, followup.text
    assert any(item["source_type"] == "case_event" for item in followup.json()["workflow"]["evidence"])


def test_unsaved_result_returns_safe_error_and_leaves_nothing_behind(demo, monkeypatch):
    # Recreate the original failure: an out-of-range value reaching the database constraint.
    monkeypatch.setattr("app.repositories.sqlalchemy_case_repository.min", lambda *_: 1.5, raising=False)
    response = analyze(demo, "I cannot sign in to my sample account.")
    body = response.json()
    assert response.status_code == 500
    assert body["error"]["code"] == "CASE_NOT_SAVED"
    assert body["request_id"] == response.headers["X-Request-ID"] != "unknown"
    assert "sign in" not in response.text and "sqlite" not in response.text.lower()
    assert count(demo, CaseModel) == count(demo, CaseMessageModel) == count(demo, AnalysisRequestModel) == 0
    monkeypatch.undo()
    monkeypatch.setattr("app.container.get_settings", lambda: Settings(demo_mode=True, environment="test"))
    assert analyze(demo, "I cannot sign in to my sample account.").status_code == 200
    assert count(demo, CaseModel) == 1


def test_all_errors_share_one_envelope_without_echoing_input(demo):
    for response in (
        demo.post(f"{API}/analyze", json={"message": "private words"}),
        demo.get(f"{API}/cases/CASE-NONE"),
        analyze(demo, "Where is my order?", key="bad key"),
    ):
        body = response.json()
        assert {"code", "message", "retryable", "details"} <= set(body["error"])
        assert body["request_id"]
        assert "private words" not in response.text


def test_conversation_is_ordered_versioned_and_survives_a_new_session(demo):
    case = analyze(demo, "The wrong item arrived in my package.").json()
    case_id = case["case_id"]
    second = turn(demo, case_id, "I ordered a blue mug but got a red one.", 1, "second-message-key").json()
    assert second["case_id"] == case_id and second["draft_revision"] == 2
    messages = demo.get(f"{API}/cases/{case_id}/messages").json()
    assert [(item["sequence"], item["kind"]) for item in messages] == [(1, "CUSTOMER"), (2, "CLARIFICATION_REQUEST"), (3, "CUSTOMER"), (4, "AGENT_DRAFT")]
    assert all(item["id"] and item["created_at"] and item["provenance"] and item["delivered"] is False for item in messages)
    assert messages[2]["provenance"] == "synthetic_customer"
    assert count(demo, CaseModel) == 1


def test_new_turn_invalidates_an_approval_and_stale_approval_is_rejected(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    assert demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 1}).json()["status"] == "AUTO_HANDLED"
    updated = turn(demo, case_id, "I checked tracking but it's confusing", 1, "second-message-key").json()
    assert updated["status"] != "AUTO_HANDLED" and updated["draft_revision"] == 2
    assert demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 1}).status_code == 409
    event = demo.get(f"{API}/cases/{case_id}/events").json()[-1]
    assert event["event_type"] == "CUSTOMER_TURN_ADDED" and event["metadata"]["approval_invalidated"] is True
    kinds = [item["kind"] for item in demo.get(f"{API}/cases/{case_id}/messages").json()]
    assert "APPROVED_REPLY" in kinds  # Earlier approval remains in the record.


def test_customer_reply_reopens_a_resolved_case(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 1})
    demo.post(f"{API}/cases/{case_id}/resolve")
    assert turn(demo, case_id, "It still hasn't arrived", 1, "second-message-key").status_code == 200
    events = [item["event_type"] for item in demo.get(f"{API}/cases/{case_id}/events").json()]
    assert events[-2:] == ["CASE_REOPENED", "CUSTOMER_TURN_ADDED"]


def test_specialist_reply_needs_confirmation_and_an_escalated_current_case(demo):
    case_id = analyze(demo, "I cannot sign in to my account.").json()["case_id"]
    url = f"{API}/cases/{case_id}/reply"
    assert demo.post(url, json={"reply": "Hello", "expected_revision": 1, "verified": False}).status_code == 422
    assert demo.post(url, json={"reply": "Hello", "expected_revision": 9, "verified": True}).status_code == 409
    saved = demo.post(url, json={"reply": "A specialist will continue here.", "expected_revision": 1, "verified": True})
    assert saved.status_code == 200 and saved.json()["status"] == "ESCALATED"
    last = demo.get(f"{API}/cases/{case_id}/messages").json()[-1]
    assert (last["kind"], last["provenance"], last["actor"]) == ("SPECIALIST_REPLY", "human_written_not_sent", "local-demo")
    ready = analyze(demo, "Where is my order?", "another-message-key").json()["case_id"]
    assert demo.post(f"{API}/cases/{ready}/reply", json={"reply": "Hi", "expected_revision": 1, "verified": True}).status_code == 409


def test_turns_are_idempotent_and_keys_cannot_be_reused(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    first = turn(demo, case_id, "Tracking says shipped", 1, "second-message-key")
    again = turn(demo, case_id, "Tracking says shipped", 1, "second-message-key")
    assert first.json()["draft_revision"] == again.json()["draft_revision"] == 2
    reused = turn(demo, case_id, "Something else", 2, "second-message-key")
    assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert count(demo, CaseMessageModel) == 4


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_turns_add_exactly_one(demo, monkeypatch, same_key):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    agent, barrier = get_ai_agent(), Barrier(2, timeout=10)
    handle = agent.handle

    def together(*args, **kwargs):
        result = handle(*args, **kwargs)
        barrier.wait()  # Both requests finish thinking before either saves.
        return result

    monkeypatch.setattr(agent, "handle", together)
    keys = ["parallel-key-one", "parallel-key-one" if same_key else "parallel-key-two"]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda key: turn(demo, case_id, "Tracking says shipped", 1, key).status_code, keys))
    assert codes == ([200, 200] if same_key else [200, 409])
    assert count(demo, CaseMessageModel) == 4


def test_failed_turn_changes_nothing_and_can_be_retried(demo, monkeypatch):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    agent = get_ai_agent()
    with monkeypatch.context() as patch:
        patch.setattr(agent, "handle", lambda *_, **__: (_ for _ in ()).throw(RuntimeError("secret internals")))
        failed = turn(demo, case_id, "Tracking says shipped", 1, "second-message-key")
    assert failed.status_code == 500 and failed.json()["error"]["retryable"] is True
    assert "secret internals" not in failed.text
    assert demo.get(f"{API}/cases/{case_id}").json()["draft_revision"] == 1
    assert turn(demo, case_id, "Tracking says shipped", 1, "second-message-key").status_code == 200


def test_workspaces_cannot_read_or_extend_each_other(demo):
    app.dependency_overrides[get_operator] = lambda: Operator("alice", "alpha")
    case_id = analyze(demo, "I cannot sign in to my account.").json()["case_id"]
    app.dependency_overrides[get_operator] = lambda: Operator("bob", "beta")
    assert demo.get(f"{API}/cases/{case_id}/messages").status_code == 404
    assert turn(demo, case_id, "hello there", 1, "second-message-key").status_code == 404
    assert demo.post(f"{API}/cases/{case_id}/reply", json={"reply": "x", "expected_revision": 1, "verified": True}).status_code == 404
    assert demo.get(f"{API}/progress/first-message-key").json() == []
    app.dependency_overrides[get_operator] = lambda: Operator("carol", "alpha", "viewer")
    assert turn(demo, case_id, "hello there", 1, "second-message-key").status_code == 403


def test_progress_reports_real_stage_states(demo):
    analyze(demo, "Where is my order?")
    stages = demo.get(f"{API}/progress/first-message-key").json()
    assert {item["name"]: item["status"] for item in stages}["correct"] == "skipped"
    assert not [item for item in stages if item["status"] in {"pending", "running"}]
    listen = progress.start("demo", "still-running-key")
    listen("intake", "running", "", 0)
    states = {item["name"]: item["status"] for item in demo.get(f"{API}/progress/still-running-key").json()}
    assert states["intake"] == "running" and states["generate"] == "pending"


def test_abandoned_reservation_is_reclaimed_but_a_fresh_one_is_not(demo):
    def reserve(age):
        from hashlib import sha256
        with Session(demo.engine) as db:
            db.add(AnalysisRequestModel(workspace_id="demo", request_key=f"reserved-{age}", fingerprint=sha256(b"Where is my order?").hexdigest(),
                                        created_at=datetime.now(timezone.utc) - timedelta(minutes=age)))
            db.commit()

    reserve(1), reserve(30)
    fresh = analyze(demo, "Where is my order?", "reserved-1")
    assert fresh.status_code == 409 and fresh.json()["error"]["code"] == "ANALYSIS_IN_PROGRESS" and fresh.headers["Retry-After"]
    assert analyze(demo, "Where is my order?", "reserved-30").status_code == 200


def test_readiness_detects_a_database_missing_new_columns(demo, tmp_path, monkeypatch):
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE support_cases (id TEXT)")
        connection.exec_driver_sql("CREATE TABLE analysis_requests (id TEXT)")
    monkeypatch.setattr("app.api.routes.system.engine", old)
    monkeypatch.setattr("app.main.engine", old)
    assert demo.get("/api/v1/system/diagnostics").json()["database"] == "needs_migration"
    assert demo.get("/health/ready").status_code == 503
    old.dispose()
