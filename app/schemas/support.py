from datetime import datetime
from typing import Literal
from pydantic import BaseModel,Field
from app.models.case import CaseStatus
from src.pipeline.workflow import WorkflowResult

class SupportAnalyzeRequest(BaseModel):
    customer_message: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Customer's support message.",
    )


class RetrievedCase(BaseModel):
    customer_text: str
    historical_response: str
    similarity: float = Field(ge=0.0, le=1.0)


class EscalationResult(BaseModel):
    should_escalate: bool
    reason: str
    reason_code: str

class PerformanceMetrics(BaseModel):
    classification_ms: float
    retrieval_ms: float
    generation_ms: float
    escalation_ms: float
    total_ms: float

class SupportAnalyzeResponse(BaseModel):
    customer_message: str
    intent: str
    intent_confidence: float = Field(ge=0.0, le=1.0)
    classification_reason: str
    case_id: str
    status: CaseStatus
    retrieved_cases: list[RetrievedCase]
    performance: PerformanceMetrics
    draft_response: str
    generation_model: str
    grounded: bool
    escalation: EscalationResult
    draft_revision: int = 1
    workflow: WorkflowResult | None = None
    priority: Literal["high", "medium", "normal"] = "normal"
    created_at: datetime | None = None
    updated_at: datetime | None = None

class DraftEditRequest(BaseModel):
    draft_response: str = Field(min_length=1, max_length=5000)
    expected_revision: int = Field(ge=1)

class ReviewActionRequest(BaseModel):
    expected_revision: int = Field(ge=1)

class FollowUpRequest(BaseModel):
    customer_message: str = Field(min_length=1, max_length=5000)
    expected_revision: int = Field(ge=1)

class SpecialistReplyRequest(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)
    expected_revision: int = Field(ge=1)
    verified: Literal[True] = Field(description="The specialist confirms they checked the facts in this reply.")

class StageProgress(BaseModel):
    name: str
    status: Literal["pending", "running", "succeeded", "failed", "skipped"]
    outcome: str = ""
    duration_ms: float = 0

class CaseMessageResponse(BaseModel):
    id: str
    sequence: int
    actor: str | None = None
    delivered: Literal[False] = Field(default=False, description="This demo has no delivery channel.")
    kind: str
    provenance: str
    content: str
    draft_revision: int | None
    created_at: str
    workflow: WorkflowResult | None = None

class SupportCaseListItem(BaseModel):
    case_id: str
    status: CaseStatus
    customer_message: str
    intent: str
    intent_confidence: float = Field(ge=0.0, le=1.0)
    draft_response: str
    generation_model: str
    grounded: bool
    escalation: EscalationResult
    performance: PerformanceMetrics
    workflow_decision: str | None = None
    draft_revision: int = 1
    title: str = ""
    risk_level: Literal["low", "medium", "high"] | None = None
    priority: Literal["high", "medium", "normal"] = Field(default="normal", description="Derived from the stored risk level and frustration signal.")
    created_at: datetime
    updated_at: datetime

class DraftRejectRequest(BaseModel):
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)

class ActivityItem(BaseModel):
    case_id: str
    title: str
    event_type: str
    actor: str
    created_at: datetime
    draft_revision: int | None = None

class CopilotRequest(BaseModel):
    command: Literal["summarize", "draft_reply", "explain_escalation", "find_policy", "next_step"] | None = None
    question: str | None = Field(default=None, max_length=500)

class CopilotSource(BaseModel):
    id: str
    title: str
    version: str | None = None
    excerpt: str
    cited: bool = False

class CopilotSuggestion(BaseModel):
    reply: str
    same_as_current: bool
    failed_checks: list[str] = Field(default_factory=list)

class CopilotResponse(BaseModel):
    case_id: str
    draft_revision: int
    command: str | None
    supported: bool
    answered_by: str = Field(description="'case_record', 'policy_composer', or the model that wrote the suggestion.")
    text: str
    sources: list[CopilotSource] = Field(default_factory=list)
    suggestion: CopilotSuggestion | None = None
