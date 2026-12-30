from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from datetime import datetime, timezone
from hashlib import sha256
from typing import Literal
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session
from app.auth import Operator, get_operator, require_reviewer
from app.db.models import CaseEventModel, CaseModel, CaseMessageModel
from app.db.session import get_db
from app.rate_limit import check_analysis_rate_limit
from app.config import get_settings
from app.services.idempotency_service import KEY_PATTERN, release_failed_analysis, reserve_analysis

from app.container import (
    get_case_event_service,
    get_case_service,
    get_support_service,
)
from app.models.case import CaseStatus, SupportCase
from app.schemas.case_event import CaseEventResponse
from app.schemas.support import (
    EscalationResult,
    PerformanceMetrics,
    RetrievedCase,
    SupportAnalyzeRequest,
    SupportAnalyzeResponse,
    SupportCaseListItem,
    DraftEditRequest,
    ReviewActionRequest,
    FollowUpRequest,
    CaseMessageResponse,
    SpecialistReplyRequest,
    StageProgress,
    ActivityItem,
    CopilotRequest,
    CopilotResponse,
    DraftRejectRequest,
)
from app.services.case_event_service import CaseEventService
from app.services.case_service import CaseService
from app.services.copilot_service import CopilotService, route
from app.services.support_service import SupportService
from app.services.evidence_reader import CaseEvidenceReader
from app.services import progress
from src.pipeline.workflow import stage_listener
from app.container import get_ai_agent
from app.api.errors import InvalidCaseStatusTransitionError
from src.pipeline.agent import SupportAgent
from src.pipeline.conversation import redact


HISTORY_TURNS = 12

router = APIRouter(
    prefix="/support",
    tags=["Support"],
)


# ---------------------------------------------------------------------------
# Response mapping
# ---------------------------------------------------------------------------


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def _priority(case: SupportCase) -> str:
    """Triage order derived from stored risk; it is not a customer-set priority."""
    flow = case.agent_result.workflow
    if flow and (flow.risk_level == "high" or "customer_frustrated" in flow.risk_signals):
        return "high"
    return "medium" if case.agent_result.escalation.should_escalate or flow and flow.risk_level == "medium" else "normal"


def _title(goal: str | None, intent: str) -> str:
    return goal or intent.replace("_", " ").capitalize()


def _case_to_response(case: SupportCase) -> SupportAnalyzeResponse:
    """
    Convert the domain support case into the detailed API response schema.

    Keeps domain models isolated from FastAPI/Pydantic response models.
    """

    result = case.agent_result

    return SupportAnalyzeResponse(
        customer_message=case.customer_message,
        intent=result.intent,
        intent_confidence=result.intent_confidence,
        classification_reason=result.classification_reason,
        case_id=case.case_id,
        status=case.status.value,
        priority=_priority(case),
        created_at=_utc(case.created_at),
        updated_at=_utc(case.updated_at),
        retrieved_cases=[
            RetrievedCase(
                customer_text=example.customer_text,
                historical_response=example.historical_response,
                similarity=example.similarity,
            )
            for example in result.retrieved_examples
        ],
        performance=PerformanceMetrics(
            classification_ms=result.timing.classification_ms,
            retrieval_ms=result.timing.retrieval_ms,
            generation_ms=result.timing.generation_ms,
            escalation_ms=result.timing.escalation_ms,
            total_ms=result.timing.total_ms,
        ),
        draft_response=result.draft_response,
        draft_revision=case.draft_revision,
        generation_model=result.generation_model,
        grounded=result.grounded,
        workflow=result.workflow,
        escalation=EscalationResult(
        should_escalate=result.escalation.should_escalate,
        reason=result.escalation.reason,
        reason_code=result.escalation.reason_code,
    ),
    )


def _case_to_list_item(case: SupportCase) -> SupportCaseListItem:
    """
    Convert a domain support case into the lightweight case-list response.

    The list representation intentionally excludes retrieved examples so the
    API does not expose unnecessary retrieval payloads.
    """

    result = case.agent_result

    return SupportCaseListItem(
        case_id=case.case_id,
        status=case.status.value,
        customer_message=case.customer_message,
        intent=result.intent,
        intent_confidence=result.intent_confidence,
        draft_response=result.draft_response,
        generation_model=result.generation_model,
        grounded=result.grounded,
        workflow_decision=result.workflow.decision if result.workflow else None,
        draft_revision=case.draft_revision,
        title=_title(result.workflow.customer_goal if result.workflow else None, result.intent),
        risk_level=result.workflow.risk_level if result.workflow else None,
        priority=_priority(case),
        created_at=_utc(case.created_at),
        updated_at=_utc(case.updated_at),
        escalation=EscalationResult(
            should_escalate=result.escalation.should_escalate,
            reason=result.escalation.reason,
            reason_code=result.escalation.reason_code,
        ),
        performance=PerformanceMetrics(
            classification_ms=result.timing.classification_ms,
            retrieval_ms=result.timing.retrieval_ms,
            generation_ms=result.timing.generation_ms,
            escalation_ms=result.timing.escalation_ms,
            total_ms=result.timing.total_ms,
        ),
    )


# ---------------------------------------------------------------------------
# AI analysis
# ---------------------------------------------------------------------------


@router.post(
    "/analyze",
    response_model=SupportAnalyzeResponse,
)
def analyze_support_case(
    request: SupportAnalyzeRequest,
    service: SupportService = Depends(get_support_service),
    case_service: CaseService = Depends(get_case_service),
    db: Session = Depends(get_db),
    operator: Operator = Depends(require_reviewer),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> SupportAnalyzeResponse:
    """
    Analyze a customer-support message with the AI support agent.

    This is the only route in this module that initializes the full AI
    dependency graph, including classification, retrieval, generation,
    response policy, and escalation policy.
    """

    if get_settings().environment == "production" and not idempotency_key:
        raise HTTPException(400, "Idempotency-Key is required")
    check_analysis_rate_limit(operator)
    if idempotency_key:
        existing_id = reserve_analysis(db, operator.workspace_id, idempotency_key, request.customer_message)
        if existing_id:
            return _case_to_response(case_service.get_case(existing_id))
    listener = stage_listener.set(progress.start(operator.workspace_id, idempotency_key) if idempotency_key else None)
    try:
        return service.analyze(request, idempotency_key=idempotency_key)
    except Exception:
        if idempotency_key:
            db.rollback()
            release_failed_analysis(db, operator.workspace_id, idempotency_key)
        raise
    finally:
        stage_listener.reset(listener)


@router.get("/progress/{request_key}", response_model=list[StageProgress])
def get_progress(request_key: str, operator: Operator = Depends(get_operator)) -> list[StageProgress]:
    """Real stage states for a request that is still running in this process."""
    # Empty means not started here yet; the UI may ask before the request itself arrives.
    return [StageProgress(**stage) for stage in progress.read(operator.workspace_id, request_key) or []]


# ---------------------------------------------------------------------------
# Case retrieval
# ---------------------------------------------------------------------------


@router.get("/overview")
def support_overview(
    operator: Operator = Depends(get_operator),
    db: Session = Depends(get_db),
) -> dict:
    """Workspace-level counts based only on persisted cases."""
    rows = db.execute(
        select(CaseModel.status, func.count())
        .where(CaseModel.workspace_id == operator.workspace_id)
        .group_by(CaseModel.status)
    ).all()
    counts = {status: count for status, count in rows}
    total = sum(counts.values())
    average_ms, escalated = db.execute(
        select(func.avg(CaseModel.total_ms), func.sum(CaseModel.should_escalate.cast(Integer)))
        .where(CaseModel.workspace_id == operator.workspace_id)
    ).one()
    return {
        "total_cases": total,
        "status_counts": counts,
        "escalation_rate": round((escalated or 0) / total, 4) if total else None,
        "average_response_ms": round(average_ms, 1) if average_ms is not None else None,
        "scope": "workspace_all_time",
    }


@router.get("/activity", response_model=list[ActivityItem])
def list_activity(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                  operator: Operator = Depends(get_operator), db: Session = Depends(get_db)) -> list[ActivityItem]:
    """Newest audit events for this workspace."""
    rows = db.execute(
        select(CaseEventModel, CaseModel.intent, CaseModel.workflow_result)
        .join(CaseModel, CaseModel.case_id == CaseEventModel.case_id)
        .where(CaseModel.workspace_id == operator.workspace_id)
        .order_by(CaseEventModel.created_at.desc(), CaseEventModel.id.desc()).limit(limit).offset(offset)
    ).all()
    return [ActivityItem(case_id=event.case_id, title=_title((flow or {}).get("customer_goal"), intent), event_type=event.event_type, actor=event.actor,
                         created_at=_utc(event.created_at),
                         draft_revision=(event.event_metadata or {}).get("new_revision") or (event.event_metadata or {}).get("draft_revision"))
            for event, intent, flow in rows]


@router.get(
    "/cases",
    response_model=list[SupportCaseListItem],
)
def list_support_cases(
    service: CaseService = Depends(get_case_service),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: CaseStatus | None = None,
    intent: str | None = Query(None, max_length=64),
    q: str | None = Query(None, max_length=120),
    sort: Literal["created", "updated"] = "created",
) -> list[SupportCaseListItem]:
    """
    List persisted support cases, newest first.

    This endpoint intentionally uses the persistence-only CaseService so
    listing cases does not initialize the AI/retrieval stack.
    """

    cases = service.list_cases(limit=limit, offset=offset, status=status.value if status else None, intent=intent, query=(q or "").strip() or None, sort=sort)

    return [
        _case_to_list_item(case)
        for case in cases
    ]


@router.get(
    "/cases/{case_id}",
    response_model=SupportAnalyzeResponse,
)
def get_support_case(
    case_id: str,
    service: CaseService = Depends(get_case_service),
) -> SupportAnalyzeResponse:
    """
    Retrieve a previously analyzed support case by case ID.
    """

    case = service.get_case(case_id)

    return _case_to_response(case)


# ---------------------------------------------------------------------------
# Case lifecycle
# ---------------------------------------------------------------------------

@router.get("/cases/{case_id}/messages", response_model=list[CaseMessageResponse])
def get_case_messages(case_id: str, service: CaseService = Depends(get_case_service),
                      db: Session = Depends(get_db), operator: Operator = Depends(get_operator)) -> list[CaseMessageResponse]:
    service.get_case(case_id)
    rows = db.scalars(select(CaseMessageModel).where(
        CaseMessageModel.case_id == case_id, CaseMessageModel.workspace_id == operator.workspace_id
    ).order_by(CaseMessageModel.sequence)).all()
    return [CaseMessageResponse(id=row.id, sequence=row.sequence, actor=row.actor, kind=row.kind, provenance=row.provenance,
                                content=row.content, draft_revision=row.draft_revision,
                                created_at=row.created_at.isoformat(), workflow=row.workflow_result) for row in rows]


@router.post("/cases/{case_id}/turns", response_model=SupportAnalyzeResponse)
def add_customer_turn(case_id: str, request: FollowUpRequest,
                      idempotency_key: str = Header(alias="Idempotency-Key"),
                      service: CaseService = Depends(get_case_service),
                      db: Session = Depends(get_db),
                      operator: Operator = Depends(require_reviewer),
                      agent: SupportAgent = Depends(get_ai_agent)) -> SupportAnalyzeResponse:
    if not KEY_PATTERN.fullmatch(idempotency_key):
        raise HTTPException(400, "Invalid Idempotency-Key")
    case = service.get_case(case_id)
    fingerprint = sha256(request.customer_message.encode()).hexdigest()

    def completed() -> SupportAnalyzeResponse | None:
        previous = db.scalar(select(CaseMessageModel).where(
            CaseMessageModel.case_id == case_id, CaseMessageModel.workspace_id == operator.workspace_id,
            CaseMessageModel.idempotency_key == idempotency_key,
        ))
        if previous is None:
            return None
        if previous.request_fingerprint != fingerprint:
            raise HTTPException(409, {"code": "IDEMPOTENCY_KEY_REUSED", "message": "This request key was already used for a different message."})
        return _case_to_response(service.get_case(case_id))

    if done := completed():
        return done
    if case.status == CaseStatus.FAILED or case.draft_revision != request.expected_revision:
        raise HTTPException(409, {"code": "CASE_CHANGED", "message": "This case changed since you opened it. Reload it, then add the message again."})
    check_analysis_rate_limit(operator)
    context = CaseEvidenceReader().read(db, operator.workspace_id, case_id, max_turns=HISTORY_TURNS)
    db.commit()  # End the read transaction: a model call can take many seconds.

    listener = stage_listener.set(progress.start(operator.workspace_id, idempotency_key))
    try:
        result = agent.handle(request.customer_message, conversation_history=context.customer_turns, previous_intent=case.agent_result.intent,
                              previous_confidence=case.agent_result.intent_confidence, clarification_rounds=context.clarification_rounds,
                              previously_escalated=case.status == CaseStatus.ESCALATED, asked_questions=context.asked_questions,
                              workspace_id=operator.workspace_id, previous_actions=context.actions)
        return _case_to_response(service.add_customer_turn(case_id, request.customer_message, result,
                                                           request.expected_revision, idempotency_key, operator.id))
    except InvalidCaseStatusTransitionError:
        # A concurrent request with the same key may have finished first.
        if done := completed():
            return done
        raise HTTPException(409, {"code": "CASE_CHANGED", "message": "This case changed while the message was being analyzed. Reload it, then add the message again."})
    finally:
        stage_listener.reset(listener)


@router.post("/cases/{case_id}/reply", response_model=SupportAnalyzeResponse)
def record_specialist_reply(case_id: str, request: SpecialistReplyRequest,
                            service: CaseService = Depends(get_case_service),
                            operator: Operator = Depends(require_reviewer)) -> SupportAnalyzeResponse:
    """Record a person's reply on an escalated case. Nothing is sent to a customer."""
    return _case_to_response(service.record_specialist_reply(case_id, request.reply.strip(), request.expected_revision, operator.id))


@router.patch("/cases/{case_id}/draft", response_model=SupportAnalyzeResponse)
def edit_support_draft(
    case_id: str,
    request: DraftEditRequest,
    service: CaseService = Depends(get_case_service),
    operator: Operator = Depends(require_reviewer),
) -> SupportAnalyzeResponse:
    return _case_to_response(service.edit_draft(case_id, request.draft_response, request.expected_revision, operator.id))


@router.post(
    "/cases/{case_id}/approve",
    response_model=SupportAnalyzeResponse,
)
def approve_support_case(
    case_id: str,
    request: ReviewActionRequest | None = Body(default=None),
    service: CaseService = Depends(get_case_service),
    operator: Operator = Depends(require_reviewer),
) -> SupportAnalyzeResponse:
    """
    Approve a reviewable case for automatic handling.

    The status transition and audit event are committed atomically by the
    CaseService unit-of-work.
    """

    case = service.update_status(
        case_id,
        CaseStatus.AUTO_HANDLED,
        actor=operator.id,
        expected_revision=request.expected_revision if request else None,
    )

    return _case_to_response(case)


@router.post("/cases/{case_id}/reject", response_model=SupportAnalyzeResponse)
def reject_draft(case_id: str, request: DraftRejectRequest, service: CaseService = Depends(get_case_service),
                 operator: Operator = Depends(require_reviewer)) -> SupportAnalyzeResponse:
    """Reject the exact draft shown. The case goes to a specialist and the reason joins the audit trail."""
    return _case_to_response(service.update_status(case_id, CaseStatus.ESCALATED, actor=operator.id,
                                                   expected_revision=request.expected_revision, rejection_reason=redact(request.reason)[0]))


@router.post("/cases/{case_id}/copilot", response_model=CopilotResponse)
def ask_copilot(case_id: str, request: CopilotRequest, service: CaseService = Depends(get_case_service),
                db: Session = Depends(get_db), operator: Operator = Depends(get_operator)) -> CopilotResponse:
    """Answer a supported question about one case. Never changes the case."""
    question = (request.question or "").strip()
    if bool(request.command) == bool(question):
        raise HTTPException(422, "Send either a command or a question")
    command = request.command or route(question)
    case = service.get_case(case_id)
    if command == "draft_reply":
        if operator.role not in {"reviewer", "admin"}:
            raise HTTPException(403, "Review permission required")
        check_analysis_rate_limit(operator)
    rows = db.scalars(select(CaseMessageModel).where(
        CaseMessageModel.case_id == case_id, CaseMessageModel.workspace_id == operator.workspace_id,
    ).order_by(CaseMessageModel.sequence)).all()
    db.expunge_all()
    db.commit()  # Drafting can take many seconds; do not hold a transaction.
    return CopilotService().answer(command, case, rows, get_ai_agent)


@router.post(
    "/cases/{case_id}/escalate",
    response_model=SupportAnalyzeResponse,
)
def escalate_support_case(
    case_id: str,
    service: CaseService = Depends(get_case_service),
    operator: Operator = Depends(require_reviewer),
) -> SupportAnalyzeResponse:
    """
    Escalate a reviewable case for human handling.

    The status transition and audit event are committed atomically by the
    CaseService unit-of-work.
    """

    case = service.update_status(
        case_id,
        CaseStatus.ESCALATED,
        actor=operator.id,
    )

    return _case_to_response(case)


@router.post(
    "/cases/{case_id}/resolve",
    response_model=SupportAnalyzeResponse,
)
def resolve_support_case(
    case_id: str,
    service: CaseService = Depends(get_case_service),
    operator: Operator = Depends(require_reviewer),
) -> SupportAnalyzeResponse:
    """
    Mark an automatically handled or escalated case as resolved.

    The status transition and audit event are committed atomically by the
    CaseService unit-of-work.
    """

    case = service.update_status(
        case_id,
        CaseStatus.RESOLVED,
        actor=operator.id,
    )

    return _case_to_response(case)


# ---------------------------------------------------------------------------
# Audit events
# ---------------------------------------------------------------------------


@router.get(
    "/cases/{case_id}/events",
    response_model=list[CaseEventResponse],
)
def get_case_events(
    case_id: str,
    case_service: CaseService = Depends(get_case_service),
    event_service: CaseEventService = Depends(get_case_event_service),
) -> list[CaseEventResponse]:
    """
    Return the immutable audit history for a support case.

    The case is validated first so an unknown case ID does not return an
    apparently valid empty event list.
    """

    case_service.get_case(case_id)

    events = event_service.list_events(case_id)

    return [
        CaseEventResponse(
            event_type=event.event_type,
            actor=event.actor,
            created_at=event.created_at,
            metadata=event.metadata,
        )
        for event in events
    ]
