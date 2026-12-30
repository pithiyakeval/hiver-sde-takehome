from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from datetime import datetime, timedelta, timezone
from typing import ClassVar
from uuid import uuid4

from app.api.errors import (
    CaseNotFoundError,
    InvalidCaseStatusTransitionError,
)
from app.models.case import CaseStatus, SupportCase
from app.models.case_event import CaseEvent, CaseEventType
from app.repositories.unit_of_work import UnitOfWork
from app.db.models import AnalysisRequestModel, CaseMessageModel
from sqlalchemy import func, select
from src.pipeline.agent import AgentResult


class CaseService:
    """
    Application service responsible for the support case lifecycle.

    The service owns transaction boundaries for case lifecycle operations.
    Case changes and their corresponding audit events are committed as
    one atomic transaction.
    """

    ALLOWED_TRANSITIONS: ClassVar[
        dict[CaseStatus, frozenset[CaseStatus]]
    ] = {
        CaseStatus.ANALYZING: frozenset(
            {
                CaseStatus.READY_FOR_REVIEW,
                CaseStatus.FAILED,
            }
        ),
        CaseStatus.READY_FOR_REVIEW: frozenset(
            {
                CaseStatus.AUTO_HANDLED,
                CaseStatus.ESCALATED,
            }
        ),
        CaseStatus.AUTO_HANDLED: frozenset(
            {
                CaseStatus.RESOLVED,
            }
        ),
        CaseStatus.ESCALATED: frozenset(
            {
                CaseStatus.RESOLVED,
            }
        ),
        CaseStatus.RESOLVED: frozenset(),
        CaseStatus.FAILED: frozenset(),
    }

    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._unit_of_work = unit_of_work

    # ------------------------------------------------------------------
    # Creation
    # ------------------------------------------------------------------

    def create_from_agent_result(
        self,
        customer_message: str,
        result: AgentResult,
        idempotency_key: str | None = None,
    ) -> SupportCase:
        """
        Create a support case and its audit event atomically.
        """

        now = datetime.now(timezone.utc)

        status = (
            CaseStatus.ESCALATED
            if result.escalation.should_escalate
            else CaseStatus.READY_FOR_REVIEW
        )

        case = SupportCase(
            case_id=self._generate_case_id(),
            customer_message=customer_message,
            status=status,
            created_at=now,
            updated_at=now,
            agent_result=result,
        )

        try:
            self._unit_of_work.cases.save(case)
            self._record_message(case, "CUSTOMER", customer_message, "customer", now)
            self._record_draft(case, result, now)

            self._unit_of_work.case_events.save(
                CaseEvent(
                    case_id=case.case_id,
                    event_type=CaseEventType.CASE_CREATED,
                    actor="system",
                    created_at=now,
                    metadata={
                        "initial_status": status.value,
                        "draft_revision": 1,
                        "draft": result.draft_response,
                        "intent": result.intent,
                        "should_escalate": (
                            result.escalation.should_escalate
                        ),
                    },
                )
            )

            if idempotency_key:
                session = getattr(self._unit_of_work, "_session", None)
                if session is None:
                    raise RuntimeError("Idempotent analysis requires a database session")
                reservation = session.scalar(select(AnalysisRequestModel).where(
                    AnalysisRequestModel.workspace_id == case.workspace_id,
                    AnalysisRequestModel.request_key == idempotency_key,
                ))
                if reservation is None or reservation.case_id is not None:
                    raise RuntimeError("Analysis reservation is missing or completed")
                reservation.case_id = case.case_id

            self._unit_of_work.commit()

            return case

        except Exception:
            self._unit_of_work.rollback()
            raise

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def get_case(self, case_id: str) -> SupportCase:
        """
        Retrieve a support case by ID.

        Raises:
            CaseNotFoundError:
                If the case does not exist.
        """

        case = self._unit_of_work.cases.get(case_id)

        if case is None:
            raise CaseNotFoundError(case_id)

        return case

    def list_cases(self, *, limit: int = 50, offset: int = 0, status: str | None = None, intent: str | None = None,
                   query: str | None = None, sort: str = "created") -> list[SupportCase]:
        """
        Return all support cases ordered newest first.
        """

        try:
            cases = self._unit_of_work.cases.list(limit=limit, offset=offset, status=status, intent=intent, query=query, sort=sort)
        except TypeError:
            cases = self._unit_of_work.cases.list()[offset:offset + limit]

        return cases

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def update_status(
        self,
        case_id: str,
        status: CaseStatus,
        *,
        actor: str = "agent",
        expected_revision: int | None = None,
        rejection_reason: str | None = None,
    ) -> SupportCase:
        """
        Transition a case and record the lifecycle event atomically.

        The status update and audit event share the same database
        transaction. If either operation fails, both are rolled back.
        """

        case = self.get_case(case_id)
        if expected_revision is not None and case.draft_revision != expected_revision:
            raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="stale_draft_revision", requested_status=status.value)

        self._validate_status_transition(
            case=case,
            requested_status=status,
        )

        previous_status = case.status
        now = datetime.now(timezone.utc)

        case.status = status
        case.updated_at = now

        event_type = CaseEventType.DRAFT_REJECTED if rejection_reason else self._event_type_for_status(status)

        try:
            transition = getattr(self._unit_of_work.cases, "transition", None)
            if transition is not None:
                if not transition(case, previous_status):
                    raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="changed", requested_status=status.value)
            else:
                self._unit_of_work.cases.update(case)

            self._unit_of_work.case_events.save(
                CaseEvent(
                    case_id=case.case_id,
                    event_type=event_type,
                    actor=actor,
                    created_at=now,
                    metadata={
                        "previous_status": previous_status.value,
                        "new_status": status.value,
                        "draft_revision": case.draft_revision,
                        **({"reason": rejection_reason} if rejection_reason else {}),
                    },
                )
            )
            if status == CaseStatus.AUTO_HANDLED:
                self._record_message(case, "APPROVED_REPLY", case.agent_result.draft_response,
                                     "human_approved_not_sent", now, revision=case.draft_revision, actor=actor)

            self._unit_of_work.commit()

            return case

        except Exception:
            self._unit_of_work.rollback()
            raise

    def edit_draft(self, case_id: str, draft_response: str, expected_revision: int, actor: str) -> SupportCase:
        case = self.get_case(case_id)
        if case.status != CaseStatus.READY_FOR_REVIEW or case.draft_revision != expected_revision:
            raise InvalidCaseStatusTransitionError(case_id=case_id, current_status=f"{case.status.value}:revision_{case.draft_revision}", requested_status="DRAFT_EDITED")
        now = datetime.now(timezone.utc)
        original = case.agent_result.draft_response
        workflow = case.agent_result.workflow
        if workflow:
            workflow = workflow.model_copy(update={"claim_validation": "not_applicable", "decision_summary": "A reviewer edited this draft; the agent's original checks no longer apply.", "customer_reply": draft_response, "validation_checks": [], "citations": []})
        case.agent_result = replace(case.agent_result, draft_response=draft_response, grounded=False, workflow=workflow)
        case.draft_revision += 1
        case.updated_at = now
        try:
            replace_draft = getattr(self._unit_of_work.cases, "replace_draft", None)
            if replace_draft is not None:
                if not replace_draft(case, expected_revision):
                    raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="changed", requested_status="DRAFT_EDITED")
            else:
                self._unit_of_work.cases.update(case)
            self._unit_of_work.case_events.save(CaseEvent(
                case_id=case_id, event_type=CaseEventType.DRAFT_EDITED, actor=actor, created_at=now,
                metadata={"previous_revision": expected_revision, "new_revision": case.draft_revision,
                          "previous_draft": original, "draft": draft_response},
            ))
            self._record_message(case, "AGENT_DRAFT", draft_response, "reviewer_edit", now, actor=actor,
                                 revision=case.draft_revision, workflow=workflow.model_dump(mode="json") if workflow else None)
            self._unit_of_work.commit()
            return case
        except Exception:
            self._unit_of_work.rollback()
            raise

    def add_customer_turn(self, case_id: str, customer_message: str, result: AgentResult,
                          expected_revision: int, idempotency_key: str, actor: str) -> SupportCase:
        case = self.get_case(case_id)
        session = getattr(self._unit_of_work, "_session", None)
        if session is None:
            raise RuntimeError("Conversation turns require database persistence")
        existing = session.scalar(select(CaseMessageModel).where(
            CaseMessageModel.case_id == case_id,
            CaseMessageModel.workspace_id == case.workspace_id,
            CaseMessageModel.idempotency_key == idempotency_key,
        ))
        if existing:
            if existing.request_fingerprint != sha256(customer_message.encode()).hexdigest():
                raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="idempotency_key_reused", requested_status="CUSTOMER_TURN_ADDED")
            return self.get_case(case_id)
        if case.draft_revision != expected_revision or case.status == CaseStatus.FAILED:
            raise InvalidCaseStatusTransitionError(case_id=case_id, current_status=f"{case.status.value}:revision_{case.draft_revision}", requested_status="CUSTOMER_TURN_ADDED")
        now = datetime.now(timezone.utc)
        previous_status = case.status
        case.agent_result = result
        case.customer_message = result.customer_message
        case.status = CaseStatus.ESCALATED if result.escalation.should_escalate else CaseStatus.READY_FOR_REVIEW
        case.draft_revision += 1
        case.updated_at = now
        try:
            replace_analysis = getattr(self._unit_of_work.cases, "replace_analysis", None)
            if not replace_analysis or not replace_analysis(case, expected_revision):
                raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="changed", requested_status="CUSTOMER_TURN_ADDED")
            self._record_message(case, "CUSTOMER", result.customer_message, "synthetic_customer", now, actor=actor, idempotency_key=idempotency_key,
                                 request_fingerprint=sha256(customer_message.encode()).hexdigest())
            self._record_draft(case, result, now)
            if previous_status == CaseStatus.RESOLVED:
                self._unit_of_work.case_events.save(CaseEvent(
                    case_id=case_id, event_type=CaseEventType.CASE_REOPENED, actor=actor, created_at=now,
                    metadata={"reason": "customer_replied_after_resolution"},
                ))
            self._unit_of_work.case_events.save(CaseEvent(
                case_id=case_id, event_type=CaseEventType.CUSTOMER_TURN_ADDED, actor=actor, created_at=now + timedelta(microseconds=1),  # after any reopen event
                metadata={"previous_status": previous_status.value, "new_status": case.status.value,
                          "draft_revision": case.draft_revision, "approval_invalidated": previous_status == CaseStatus.AUTO_HANDLED,
                          "decision": result.workflow.decision if result.workflow else None, "trace_id": result.workflow.trace_id if result.workflow else None},
            ))
            self._unit_of_work.commit()
            return case
        except Exception:
            self._unit_of_work.rollback()
            raise

    def record_specialist_reply(self, case_id: str, reply: str, expected_revision: int, actor: str) -> SupportCase:
        """Record a person's own reply on an escalated case. The case stays escalated until resolved."""
        case = self.get_case(case_id)
        if case.status != CaseStatus.ESCALATED or case.draft_revision != expected_revision:
            raise InvalidCaseStatusTransitionError(case_id=case_id, current_status=f"{case.status.value}:revision_{case.draft_revision}", requested_status="SPECIALIST_REPLY_RECORDED")
        now = datetime.now(timezone.utc)
        case.updated_at = now
        try:
            # Same conditional update as a transition: it fails if a newer customer turn arrived.
            if not self._unit_of_work.cases.transition(case, CaseStatus.ESCALATED):
                raise InvalidCaseStatusTransitionError(case_id=case_id, current_status="changed", requested_status="SPECIALIST_REPLY_RECORDED")
            self._record_message(case, "SPECIALIST_REPLY", reply, "human_written_not_sent", now, revision=case.draft_revision, actor=actor)
            self._unit_of_work.case_events.save(CaseEvent(
                case_id=case_id, event_type=CaseEventType.SPECIALIST_REPLY_RECORDED, actor=actor, created_at=now,
                metadata={"draft_revision": case.draft_revision, "facts_confirmed_by_specialist": True},
            ))
            self._unit_of_work.commit()
            return case
        except Exception:
            self._unit_of_work.rollback()
            raise

    def _record_draft(self, case: SupportCase, result: AgentResult, at: datetime) -> None:
        workflow = result.workflow
        kind = "CLARIFICATION_REQUEST" if workflow and workflow.decision == "NEEDS_CLARIFICATION" else "AGENT_DRAFT"
        self._record_message(case, kind, result.draft_response, "agent_proposal", at, revision=case.draft_revision,
                             workflow=workflow.model_dump(mode="json") if workflow else None, actor="agent")

    def _record_message(self, case: SupportCase, kind: str, content: str, provenance: str,
                        at: datetime, revision: int | None = None, workflow: dict | None = None,
                        idempotency_key: str | None = None, request_fingerprint: str | None = None,
                        actor: str | None = None) -> None:
        session = getattr(self._unit_of_work, "_session", None)
        if session is None:
            return
        last = session.scalar(select(func.max(CaseMessageModel.sequence)).where(CaseMessageModel.case_id == case.case_id))
        session.add(CaseMessageModel(case_id=case.case_id, workspace_id=case.workspace_id, sequence=(last or 0) + 1, actor=actor,
                                     kind=kind, provenance=provenance, content=content,
                                     draft_revision=revision, workflow_result=workflow,
                                     idempotency_key=idempotency_key, request_fingerprint=request_fingerprint,
                                     created_at=at))
        session.flush()

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    @classmethod
    def _validate_status_transition(
        cls,
        *,
        case: SupportCase,
        requested_status: CaseStatus,
    ) -> None:
        allowed_statuses = cls.ALLOWED_TRANSITIONS.get(
            case.status,
            frozenset(),
        )

        if requested_status in allowed_statuses:
            return

        raise InvalidCaseStatusTransitionError(
            case_id=case.case_id,
            current_status=case.status.value,
            requested_status=requested_status.value,
        )

    # ------------------------------------------------------------------
    # Event mapping
    # ------------------------------------------------------------------

    @staticmethod
    def _event_type_for_status(
        status: CaseStatus,
    ) -> CaseEventType:
        mapping = {
            CaseStatus.AUTO_HANDLED: CaseEventType.CASE_APPROVED,
            CaseStatus.ESCALATED: CaseEventType.CASE_ESCALATED,
            CaseStatus.RESOLVED: CaseEventType.CASE_RESOLVED,
            CaseStatus.FAILED: CaseEventType.CASE_FAILED,
        }

        try:
            return mapping[status]
        except KeyError as exc:
            raise ValueError(
                f"No audit event is defined for status '{status.value}'."
            ) from exc

    # ------------------------------------------------------------------
    # Case ID
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_case_id() -> str:
        """Generate a human-readable unique case identifier."""

        return f"CASE-{uuid4().hex[:8].upper()}"
