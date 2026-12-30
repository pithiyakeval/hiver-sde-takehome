"""Workspace-scoped, read-only case history and recorded support actions."""

from dataclasses import dataclass
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import CaseNotFoundError
from app.db.models import CaseEventModel, CaseMessageModel, CaseModel
from src.knowledge.case_actions import RecordedAction

ACTION_LABELS = {
    "CASE_APPROVED": "A draft was approved for review use; no delivery is recorded",
    "CASE_ESCALATED": "The case was escalated to a person",
    "SPECIALIST_REPLY_RECORDED": "A specialist reply was recorded; no delivery is recorded",
    "CASE_RESOLVED": "A reviewer marked the case resolved",
    "CASE_REOPENED": "The case was reopened after a new customer message",
}


@dataclass(frozen=True)
class AuthorizedCaseHistory:
    customer_turns: list[str]
    asked_questions: list[str]
    clarification_rounds: int
    actions: list[RecordedAction]


class CaseEvidenceReader:
    def read(self, db: Session, workspace_id: str, case_id: str, *, max_turns: int = 12) -> AuthorizedCaseHistory:
        if not db.scalar(select(CaseModel.id).where(CaseModel.case_id == case_id, CaseModel.workspace_id == workspace_id)):
            raise CaseNotFoundError(case_id)
        messages = db.scalars(select(CaseMessageModel).where(
            CaseMessageModel.case_id == case_id, CaseMessageModel.workspace_id == workspace_id,
            CaseMessageModel.kind.in_(["CUSTOMER", "AGENT_DRAFT", "CLARIFICATION_REQUEST"]),
        ).order_by(CaseMessageModel.sequence)).all()
        events = db.scalars(select(CaseEventModel).join(CaseModel, CaseEventModel.case_id == CaseModel.case_id).where(
            CaseEventModel.case_id == case_id, CaseModel.workspace_id == workspace_id,
            CaseEventModel.event_type.in_(ACTION_LABELS),
        ).order_by(CaseEventModel.created_at, CaseEventModel.id)).all()
        return AuthorizedCaseHistory(
            customer_turns=[row.content for row in messages if row.kind == "CUSTOMER"][-max_turns:],
            asked_questions=[question for row in messages if row.provenance == "agent_proposal"
                             for question in (row.workflow_result or {}).get("clarifying_questions", [])],
            clarification_rounds=sum(row.kind == "CLARIFICATION_REQUEST" for row in messages),
            actions=[RecordedAction(f"case-event-{row.id}", ACTION_LABELS[row.event_type], row.actor) for row in events],
        )
