"""Typed, reviewable outcome of one bounded support workflow."""

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Literal
from pydantic import BaseModel, Field

StageName = Literal["intake", "understand", "plan", "retrieve", "assess", "decide", "generate", "validate", "correct", "final_gate"]
STAGE_ORDER: tuple[str, ...] = ("intake", "understand", "plan", "retrieve", "assess", "decide", "generate", "validate", "correct", "final_gate")

# Set by the API layer to receive real stage transitions while the agent runs.
stage_listener: ContextVar[Callable[[str, str, str, float], None] | None] = ContextVar("stage_listener", default=None)


class EvidenceReference(BaseModel):
    id: str
    source_type: Literal["customer_message", "approved_policy", "historical_example", "verified_synthetic_order", "case_event"]
    summary: str
    similarity: float | None = None
    limitation: str
    title: str = ""
    version: str | None = None
    turn: int | None = None
    cited: bool = False


class WorkflowStage(BaseModel):
    name: StageName
    outcome: str
    duration_ms: float = Field(ge=0)
    status: Literal["succeeded", "failed", "skipped"] = "succeeded"


class NextStep(BaseModel):
    action: str
    owner: Literal["customer", "reviewer", "system"]
    condition: str


class DecisionFactor(BaseModel):
    kind: Literal["fact", "policy", "missing", "rule"]
    text: str
    source_id: str | None = None


class ValidationCheck(BaseModel):
    name: str
    passed: bool
    detail: str


class WorkflowResult(BaseModel):
    version: Literal["1.0", "2.0"] = "1.0"
    trace_id: str
    case_summary: str
    language: str = "und"
    redacted_entities: list[str] = Field(default_factory=list)
    goal: str
    customer_goal: str = ""
    primary_intent: str = ""
    secondary_intents: list[str] = Field(default_factory=list)
    intents: list[str]
    observed_facts: list[str]
    missing_information: list[str]
    evidence: list[EvidenceReference]
    uncertainty: list[str]
    risk_signals: list[str]
    risk_level: Literal["low", "medium", "high"] = "medium"
    decision: Literal["DRAFT_READY", "NEEDS_CLARIFICATION", "HUMAN_REVIEW"]
    reason_codes: list[str]
    decision_summary: str
    next_steps: list[str]
    resolution_plan: list[NextStep] = Field(default_factory=list)
    customer_reply: str = ""
    citations: list[str] = Field(default_factory=list)
    claim_validation: Literal["passed", "blocked", "not_applicable"]
    model_version: str = "unknown"
    prompt_version: str = "unknown"
    policy_version: str = "unknown"
    confidence_calibration: Literal["uncalibrated"] = "uncalibrated"
    stages: list[WorkflowStage]
    # Added in 2.0; defaults keep earlier stored records readable.
    turn: int = 1
    previous_intent: str | None = None
    intent_changed: bool = False
    attempted_steps: list[str] = Field(default_factory=list)
    corrections: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    decision_factors: list[DecisionFactor] = Field(default_factory=list)
    validation_checks: list[ValidationCheck] = Field(default_factory=list)
    correction_used: Literal["none", "retrieval", "draft"] = "none"
    degraded: bool = False
    degraded_reason: str | None = None
    rejected_draft_problems: list[str] = Field(default_factory=list)
    internal_notes: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)


class StageRecorder:
    """Times each stage and reports real transitions as they happen."""

    def __init__(self) -> None:
        self.stages: list[WorkflowStage] = []
        self._listener = stage_listener.get()

    def _notify(self, name: str, status: str, outcome: str = "", duration_ms: float = 0) -> None:
        if self._listener:
            self._listener(name, status, outcome, duration_ms)

    @contextmanager
    def stage(self, name: StageName):
        started = time.perf_counter()
        record: dict[str, str] = {"outcome": "", "status": "succeeded"}
        self._notify(name, "running")
        try:
            yield record
        except Exception:
            self._notify(name, "failed", "error", (time.perf_counter() - started) * 1000)
            raise
        duration = round((time.perf_counter() - started) * 1000, 2)
        self.stages.append(WorkflowStage(name=name, outcome=record["outcome"], status=record["status"], duration_ms=duration))
        self._notify(name, record["status"], record["outcome"], duration)

    def skip(self, name: StageName, reason: str) -> None:
        self.stages.append(WorkflowStage(name=name, outcome=reason, status="skipped", duration_ms=0))
        self._notify(name, "skipped", reason)

    def duration(self, *names: str) -> float:
        return round(sum(item.duration_ms for item in self.stages if item.name in names), 2)
