"""Search, activity, draft rejection and Copilot contracts."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import Operator, get_operator
from app.db.models import CaseEventModel, CaseMessageModel
from app.main import app
from app.services.copilot_service import route
from tests.test_conversation_api import API, analyze, demo, turn  # noqa: F401  (fixture)


def ask(client, case_id, **body):
    return client.post(f"{API}/cases/{case_id}/copilot", json=body)


def rows(client):
    with Session(client.engine) as db:
        return db.scalar(select(func.count()).select_from(CaseMessageModel)), db.scalar(select(func.count()).select_from(CaseEventModel))


def test_list_supports_search_sort_and_triage_fields(demo):
    order = analyze(demo, "Where is my order?", "first-message-key").json()["case_id"]
    account = analyze(demo, "I cannot sign in to my sample account.", "second-message-key").json()["case_id"]
    turn(demo, order, "Never mind the order, now I see I was charged twice.", 1, "third-message-key")
    listing = lambda query: [item["case_id"] for item in demo.get(f"{API}/cases", params=query).json()]
    assert listing({}) == [account, order]
    assert listing({"sort": "updated"}) == [order, account]
    assert listing({"q": "SIGN IN"}) == [account]
    assert listing({"q": "where is my order"}) == [order], "earlier messages are searched too"
    assert listing({"q": account.lower()}) == [account]
    assert listing({"q": "%"}) == []
    item = demo.get(f"{API}/cases", params={"q": account}).json()[0]
    assert item["priority"] == item["risk_level"] == "high" and item["title"] and item["updated_at"].endswith("Z")


def test_reject_is_bound_to_the_draft_shown_and_records_why(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    demo.patch(f"{API}/cases/{case_id}/draft", json={"draft_response": "Please open your order details.", "expected_revision": 1})
    assert demo.post(f"{API}/cases/{case_id}/reject", json={"expected_revision": 1, "reason": "Out of date"}).status_code == 409
    assert demo.post(f"{API}/cases/{case_id}/reject", json={"expected_revision": 2, "reason": ""}).status_code == 422
    done = demo.post(f"{API}/cases/{case_id}/reject", json={"expected_revision": 2, "reason": "Wrong tone, mail me at a@b.com"})
    assert done.json()["status"] == "ESCALATED"
    event = demo.get(f"{API}/cases/{case_id}/events").json()[-1]
    assert event["event_type"] == "DRAFT_REJECTED"
    assert event["metadata"]["draft_revision"] == 2 and event["metadata"]["reason"] == "Wrong tone, mail me at [EMAIL]"
    assert demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 2}).status_code == 409


def test_activity_is_newest_first_and_workspace_scoped(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    demo.post(f"{API}/cases/{case_id}/approve", json={"expected_revision": 1})
    assert [item["event_type"] for item in demo.get(f"{API}/activity").json()] == ["CASE_APPROVED", "CASE_CREATED"]
    app.dependency_overrides[get_operator] = lambda: Operator("bob", "beta")
    assert demo.get(f"{API}/activity").json() == []
    assert demo.get(f"{API}/cases", params={"q": "order"}).json() == []
    assert ask(demo, case_id, command="summarize").status_code == 404


def test_copilot_answers_from_the_case_and_changes_nothing(demo):
    case_id = analyze(demo, "I cannot sign in to my sample account.").json()["case_id"]
    turn(demo, case_id, "I already used account recovery, but the reset email never arrived.", 1, "second-message-key")
    before = rows(demo)
    summary = ask(demo, case_id, command="summarize").json()
    assert summary["answered_by"] == "case_record"
    assert "cannot sign in" in summary["text"] and "Already tried" in summary["text"] and "with a specialist" in summary["text"]
    why = ask(demo, case_id, question="Why was this escalated?").json()
    assert why["command"] == "explain_escalation" and "Rule:" in why["text"]
    policy = ask(demo, case_id, command="find_policy").json()
    assert policy["sources"] and all(item["id"].startswith("ACC-01") and item["version"] for item in policy["sources"])
    assert "Your team" in ask(demo, case_id, command="next_step").json()["text"]
    draft = ask(demo, case_id, command="draft_reply").json()
    current = demo.get(f"{API}/cases/{case_id}").json()
    assert draft["answered_by"] == "policy_composer"
    assert draft["suggestion"]["reply"] == current["draft_response"] and draft["suggestion"]["same_as_current"]
    assert current["draft_revision"] == 2 and rows(demo) == before


@pytest.mark.parametrize("question", ["Send this to the customer", "Refund the customer now", "What is the weather?", "Approve it"])
def test_copilot_refuses_what_it_cannot_do(demo, question):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    answer = ask(demo, case_id, question=question).json()
    assert answer["supported"] is False and answer["suggestion"] is None
    assert demo.get(f"{API}/cases/{case_id}").json()["status"] == "READY_FOR_REVIEW"


def test_copilot_is_honest_without_policy_or_escalation(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    assert "not escalated" in ask(demo, case_id, command="explain_escalation").json()["text"]
    from app.services.copilot_service import CopilotService
    from types import SimpleNamespace as N
    empty = N(case_id="C", draft_revision=1, agent_result=N(workflow=N(evidence=[])))
    assert CopilotService()._find_policy(empty, [], None).text.startswith("No verified policy source available.")


def test_viewers_can_ask_but_not_draft(demo):
    case_id = analyze(demo, "Where is my order?").json()["case_id"]
    app.dependency_overrides[get_operator] = lambda: Operator("vi", "demo", "viewer")
    assert ask(demo, case_id, command="summarize").status_code == 200
    assert ask(demo, case_id, command="draft_reply").status_code == 403
    assert demo.post(f"{API}/cases/{case_id}/reject", json={"expected_revision": 1, "reason": "no thanks"}).status_code == 403


def test_question_routing():
    assert route("Draft a polite response") == "draft_reply"
    assert route("Find relevant policy") == "find_policy"
    assert route("Suggest next step") == "next_step"
    assert route("Which policy covers refunds?") == "find_policy"
    assert route("please refund them") is None
