from src.escalation.policy import EscalationPolicy
from src.generation.generator import ResponseGenerator
from src.generation.mock_provider import MockLLMProvider
from src.generation.response_policy import ResponsePolicy
from src.intents.classifier import IntentClassifier
from src.pipeline.agent import SupportAgent
from src.pipeline.workflow import WorkflowResult
from src.retrieval.tfidf_retriever import TfidfRetriever


def build_agent(
    provider: MockLLMProvider,
) -> SupportAgent:
    classifier = IntentClassifier()
    retriever = TfidfRetriever()
    generator = ResponseGenerator(provider)
    escalation_policy = EscalationPolicy()
    response_policy = ResponsePolicy()

    return SupportAgent(
        classifier=classifier,
        retriever=retriever,
        generator=generator,
        escalation_policy=escalation_policy,
        response_policy=response_policy,
        retrieval_top_k=3,
    )


def test_support_agent_returns_complete_result():
    agent = build_agent(
        MockLLMProvider(
            response=(
                "We're sorry for the delay. "
                "Please check your latest tracking update."
            )
        )
    )

    result = agent.handle(
        "My order was supposed to arrive yesterday "
        "but it is still not here."
    )

    assert result.customer_message
    assert result.intent
    assert 0.0 <= result.intent_confidence <= 1.0

    assert len(result.retrieved_examples) == 3

    assert result.draft_response

    assert isinstance(result.grounded, bool)

    assert isinstance(result.escalation.should_escalate, bool)
    assert result.escalation.reason

    assert result.timing.classification_ms >= 0
    assert result.timing.retrieval_ms >= 0
    assert result.timing.generation_ms >= 0
    assert result.timing.escalation_ms >= 0
    assert result.timing.total_ms >= 0
    assert result.workflow is not None
    assert result.workflow.confidence_calibration == "uncalibrated"
    assert [stage.name for stage in result.workflow.stages] == [
        "intake", "understand", "plan", "retrieve", "assess", "decide", "generate", "validate", "correct", "final_gate"
    ]
    assert result.workflow.evidence[0].source_type == "customer_message"
    historical = [item for item in result.workflow.evidence if item.source_type == "historical_example"]
    assert len(historical) == 3
    assert all("cannot establish" in item.limitation for item in historical)
    assert all(item.version for item in result.workflow.evidence if item.source_type == "approved_policy")


def test_unclear_request_is_clarified_once_then_escalated():
    agent = build_agent(
        MockLLMProvider(
            response="Could you provide more details?"
        )
    )

    result = agent.handle("asdf qwerty xyz")

    assert result.workflow is not None
    assert result.workflow.decision == "NEEDS_CLARIFICATION"
    assert result.workflow.clarifying_questions
    assert result.escalation.reason

    again = agent.handle("hmm", ["asdf qwerty xyz"], result.intent, result.intent_confidence, clarification_rounds=1,
                         asked_questions=result.workflow.clarifying_questions)
    assert again.escalation.should_escalate is True
    assert again.workflow.decision == "HUMAN_REVIEW"


def test_sensitive_contact_details_are_redacted_before_agent_processing():
    agent = build_agent(MockLLMProvider(response="Please check the order details in your account."))
    result = agent.handle("My order status is unclear. Email me at demo@example.test or call +1 555 123 4567.")
    assert "demo@example.test" not in result.customer_message
    assert "555 123 4567" not in result.customer_message
    assert result.workflow is not None
    assert set(result.workflow.redacted_entities) == {"email", "number_or_reference"}
    assert "demo@example.test" not in result.workflow.model_dump_json()


def test_earlier_workflow_record_still_validates_with_new_display_fields():
    agent = build_agent(MockLLMProvider(response="Please check your order details."))
    payload = agent.handle("Where is my fictional order?").workflow.model_dump()
    for key in ("language", "redacted_entities", "customer_goal", "primary_intent", "secondary_intents", "risk_level", "resolution_plan", "customer_reply", "citations", "model_version", "prompt_version", "policy_version"):
        payload.pop(key)
    restored = WorkflowResult.model_validate(payload)
    assert restored.model_version == "unknown"
    assert restored.redacted_entities == []
