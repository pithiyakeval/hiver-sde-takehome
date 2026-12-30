from datetime import datetime, timezone
from typing import List

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.db.models import CaseMessageModel, CaseModel, CaseRetrievalModel
from app.models.case import CaseStatus, SupportCase
from app.repositories.case_repository import CaseRepository
from src.escalation.policy import EscalationDecision
from src.generation.models import RetrievedExample
from src.pipeline.agent import AgentResult, AgentTiming
from src.pipeline.workflow import WorkflowResult


class SqlAlchemyCaseRepository(CaseRepository):
    """
    SQLAlchemy implementation of the support-case repository.

    This repository is transaction-neutral.

    It never commits or rolls back the database transaction. The owning
    UnitOfWork controls transaction boundaries.
    """

    def __init__(self, session: Session, workspace_id: str = "demo") -> None:
        self._session = session
        self._workspace_id = workspace_id

    def save(self, case: SupportCase) -> SupportCase:
        """
        Persist a new case within the current transaction.

        The transaction is not committed here.
        """

        case.workspace_id = self._workspace_id
        case_model = self._to_model(case)

        self._session.add(case_model)
        self._save_retrievals(case)

        self._session.flush()

        return case

    def get(self, case_id: str) -> SupportCase | None:
        statement = select(CaseModel).where(
            CaseModel.case_id == case_id, CaseModel.workspace_id == self._workspace_id
        )

        case_model = self._session.scalar(statement)

        if case_model is None:
            return None

        retrievals = self._get_retrievals(case_id)

        return self._to_domain(
            case_model,
            retrievals,
        )

    def list(self, *, limit: int = 50, offset: int = 0, status: str | None = None, intent: str | None = None,
             query: str | None = None, sort: str = "created") -> List[SupportCase]:
        statement = (
            select(CaseModel).where(CaseModel.workspace_id == self._workspace_id)
            .order_by((CaseModel.updated_at if sort == "updated" else CaseModel.created_at).desc(), CaseModel.case_id.desc())
            .limit(limit).offset(offset)
        )
        if status:
            statement = statement.where(CaseModel.status == status)
        if intent:
            statement = statement.where(CaseModel.intent == intent)
        if query:
            # Earlier customer messages count too, not only the latest one shown on the case.
            earlier = select(CaseMessageModel.case_id).where(
                CaseMessageModel.workspace_id == self._workspace_id, CaseMessageModel.kind == "CUSTOMER",
                CaseMessageModel.content.icontains(query, autoescape=True))
            statement = statement.where(or_(
                CaseModel.case_id.icontains(query, autoescape=True), CaseModel.customer_message.icontains(query, autoescape=True),
                CaseModel.intent.icontains("_".join(query.split()), autoescape=True), CaseModel.case_id.in_(earlier)))

        case_models = self._session.scalars(statement).all()

        retrievals = self._session.scalars(select(CaseRetrievalModel).where(CaseRetrievalModel.case_id.in_([item.case_id for item in case_models])).order_by(CaseRetrievalModel.rank.asc())).all() if case_models else []
        by_case: dict[str, list[CaseRetrievalModel]] = {item.case_id: [] for item in case_models}
        for retrieval in retrievals:
            by_case[retrieval.case_id].append(retrieval)
        return [
            self._to_domain(
                case_model,
                by_case[case_model.case_id],
            )
            for case_model in case_models
        ]

    def update(self, case: SupportCase) -> SupportCase:
        """
        Update an existing case within the current transaction.

        The transaction is not committed here.
        """

        statement = select(CaseModel).where(
            CaseModel.case_id == case.case_id, CaseModel.workspace_id == self._workspace_id
        )

        case_model = self._session.scalar(statement)

        if case_model is None:
            raise KeyError(
                f"Case not found: {case.case_id}"
            )

        self._update_model(
            case_model,
            case,
        )

        self._session.flush()

        return case

    def transition(self, case: SupportCase, previous_status: CaseStatus) -> bool:
        result = self._session.execute(
            update(CaseModel)
            .where(
                CaseModel.case_id == case.case_id,
                CaseModel.workspace_id == self._workspace_id,
                CaseModel.status == previous_status.value,
                CaseModel.draft_revision == case.draft_revision,
            )
            .values(status=case.status.value, updated_at=case.updated_at)
        )
        self._session.flush()
        return result.rowcount == 1

    def replace_draft(self, case: SupportCase, expected_revision: int) -> bool:
        result = self._session.execute(
            update(CaseModel)
            .where(CaseModel.case_id == case.case_id,
                   CaseModel.workspace_id == self._workspace_id,
                   CaseModel.status == CaseStatus.READY_FOR_REVIEW.value,
                   CaseModel.draft_revision == expected_revision)
            .values(draft_response=case.agent_result.draft_response,
                    grounded=False,
                    workflow_result=case.agent_result.workflow.model_dump(mode="json") if case.agent_result.workflow else None,
                    draft_revision=expected_revision + 1,
                    updated_at=case.updated_at)
        )
        self._session.flush()
        return result.rowcount == 1

    def replace_analysis(self, case: SupportCase, expected_revision: int) -> bool:
        analysis = case.agent_result
        result = self._session.execute(
            update(CaseModel)
            .where(CaseModel.case_id == case.case_id,
                   CaseModel.workspace_id == self._workspace_id,
                   CaseModel.draft_revision == expected_revision,
                   CaseModel.status != CaseStatus.FAILED.value)
            .values(customer_message=case.customer_message, status=case.status.value,
                    intent=analysis.intent, intent_confidence=analysis.intent_confidence,
                    classification_reason=analysis.classification_reason,
                    draft_response=analysis.draft_response, draft_revision=case.draft_revision,
                    generation_model=analysis.generation_model, grounded=analysis.grounded,
                    should_escalate=analysis.escalation.should_escalate,
                    escalation_reason=analysis.escalation.reason,
                    escalation_reason_code=analysis.escalation.reason_code,
                    classification_ms=analysis.timing.classification_ms,
                    retrieval_ms=analysis.timing.retrieval_ms,
                    generation_ms=analysis.timing.generation_ms,
                    escalation_ms=analysis.timing.escalation_ms,
                    total_ms=analysis.timing.total_ms,
                    workflow_result=analysis.workflow.model_dump(mode="json") if analysis.workflow else None,
                    updated_at=case.updated_at)
        )
        if result.rowcount != 1:
            return False
        self._session.execute(
            CaseRetrievalModel.__table__.delete().where(CaseRetrievalModel.case_id == case.case_id)
        )
        self._save_retrievals(case)
        self._session.flush()
        return True

    def _get_retrievals(
        self,
        case_id: str,
    ) -> List[CaseRetrievalModel]:
        statement = (
            select(CaseRetrievalModel)
            .where(
                CaseRetrievalModel.case_id == case_id
            )
            .order_by(
                CaseRetrievalModel.rank.asc()
            )
        )

        return list(
            self._session.scalars(statement).all()
        )

    def _save_retrievals(
        self,
        case: SupportCase,
    ) -> None:
        for rank, example in enumerate(
            case.agent_result.retrieved_examples,
            start=1,
        ):
            retrieval = CaseRetrievalModel(
                case_id=case.case_id,
                customer_text=example.customer_text,
                historical_response=example.historical_response,
                similarity=min(1.0, max(0.0, example.similarity)),
                rank=rank,
                created_at=datetime.now(timezone.utc),
            )

            self._session.add(retrieval)

    @staticmethod
    def _to_model(
        case: SupportCase,
    ) -> CaseModel:
        result = case.agent_result

        return CaseModel(
            case_id=case.case_id,
            workspace_id=case.workspace_id,
            customer_message=case.customer_message,
            status=case.status.value,
            intent=result.intent,
            intent_confidence=result.intent_confidence,
            classification_reason=result.classification_reason,
            draft_response=result.draft_response,
            generation_model=result.generation_model,
            draft_revision=case.draft_revision,
            grounded=result.grounded,
            workflow_result=result.workflow.model_dump(mode="json") if result.workflow else None,
            should_escalate=result.escalation.should_escalate,
            escalation_reason=result.escalation.reason,
            escalation_reason_code=result.escalation.reason_code,
            classification_ms=result.timing.classification_ms,
            retrieval_ms=result.timing.retrieval_ms,
            generation_ms=result.timing.generation_ms,
            escalation_ms=result.timing.escalation_ms,
            total_ms=result.timing.total_ms,
            created_at=case.created_at,
            updated_at=case.updated_at,
        )

    @staticmethod
    def _update_model(
        model: CaseModel,
        case: SupportCase,
    ) -> None:
        model.status = case.status.value
        model.draft_response = case.agent_result.draft_response
        model.draft_revision = case.draft_revision
        model.updated_at = case.updated_at

    @staticmethod
    def _to_domain(
        model: CaseModel,
        retrievals: List[CaseRetrievalModel],
    ) -> SupportCase:
        retrieved_examples = [
            RetrievedExample(
                customer_text=retrieval.customer_text,
                historical_response=retrieval.historical_response,
                similarity=retrieval.similarity,
            )
            for retrieval in retrievals
        ]

        escalation = EscalationDecision(
            should_escalate=model.should_escalate,
            reason=model.escalation_reason,
            reason_code=model.escalation_reason_code,
        )

        timing = AgentTiming(
            classification_ms=model.classification_ms,
            retrieval_ms=model.retrieval_ms,
            generation_ms=model.generation_ms,
            escalation_ms=model.escalation_ms,
            total_ms=model.total_ms,
        )

        agent_result = AgentResult(
            customer_message=model.customer_message,
            intent=model.intent,
            intent_confidence=model.intent_confidence,
            classification_reason=model.classification_reason,
            retrieved_examples=retrieved_examples,
            draft_response=model.draft_response,
            generation_model=model.generation_model,
            grounded=model.grounded,
            escalation=escalation,
            timing=timing,
            workflow=WorkflowResult.model_validate(model.workflow_result) if model.workflow_result else None,
        )

        return SupportCase(
            case_id=model.case_id,
            workspace_id=model.workspace_id,
            customer_message=model.customer_message,
            status=CaseStatus(model.status),
            created_at=model.created_at,
            updated_at=model.updated_at,
            agent_result=agent_result,
            draft_revision=model.draft_revision,
        )
