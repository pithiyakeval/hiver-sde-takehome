"""Read-only Copilot commands over one persisted case.

Answers are assembled from the stored case record. Only ``draft_reply`` runs the
drafting agent, and it returns a proposal: nothing is saved, approved or sent.
"""

import re
from typing import Literal

from app.models.case import CaseStatus, SupportCase
from app.schemas.support import CopilotResponse, CopilotSource, CopilotSuggestion
from src.generation.composer import TOPIC
from src.pipeline.agent import SupportAgent

Command = Literal["summarize", "draft_reply", "explain_escalation", "find_policy", "next_step"]
RECORD = "case_record"
SUPPORTED = "I can summarize this case, draft a reply, explain the escalation, find the relevant policy, or suggest the next step."
NO_POLICY = "No verified policy source available."
_ROUTES: list[tuple[Command, re.Pattern[str]]] = [
    ("explain_escalation", re.compile(r"\b(?:escalat\w*|why (?:is|was|does|did)|human review|risk\w*|specialist)\b", re.I)),
    ("find_policy", re.compile(r"\b(?:polic(?:y|ies)|rules?|evidence|sources?|guidelines?)\b", re.I)),
    ("next_step", re.compile(r"\b(?:next|what (?:should|do|can) (?:i|we)|plan|recommend\w*)\b", re.I)),
    ("draft_reply", re.compile(r"\b(?:draft|write|reply|respond|response|rewrite|rephrase|answer the customer)\b", re.I)),
    ("summarize", re.compile(r"\b(?:summar\w+|recap|overview|tl;?dr|what happened|catch me up)\b", re.I)),
]
# Requests for actions this product cannot perform must not be answered as if they were questions.
_ACTION = re.compile(r"\b(?:send|refund|cancel|unlock|reset|approve|resolve|delete|ship|charge|call|email)\b", re.I)
_ASKS_ABOUT = re.compile(r"^\s*(?:why|what|which|how|explain|show|find|summar\w+|draft|write|suggest)\b", re.I)


def route(question: str) -> Command | None:
    if _ACTION.search(question) and not _ASKS_ABOUT.search(question):
        return None
    return next((command for command, pattern in _ROUTES if pattern.search(question)), None)


class CopilotService:
    def answer(self, command: Command | None, case: SupportCase, messages: list, agent_factory) -> CopilotResponse:
        if command is None:
            return self._reply(case, None, "I can't do that. " + SUPPORTED + " Approving, escalating and resolving stay with you, in the case itself.", supported=False)
        if case.agent_result.workflow is None and command != "draft_reply":
            return self._reply(case, command, "This case was created before decision records were kept, so there is nothing to explain from.")
        return getattr(self, f"_{command}")(case, messages, agent_factory)

    @staticmethod
    def _reply(case: SupportCase, command: Command | None, text: str, *, sources: list[CopilotSource] | None = None,
               supported: bool = True, answered_by: str = RECORD, suggestion: CopilotSuggestion | None = None) -> CopilotResponse:
        return CopilotResponse(case_id=case.case_id, draft_revision=case.draft_revision, command=command, supported=supported,
                               answered_by=answered_by, text=text, sources=sources or [], suggestion=suggestion)

    @staticmethod
    def _policies(case: SupportCase, *, cited_first: bool = True) -> list[CopilotSource]:
        found = [item for item in case.agent_result.workflow.evidence if item.source_type == "approved_policy"]
        if cited_first:
            found.sort(key=lambda item: not item.cited)
        return [CopilotSource(id=item.id, title=item.title or item.id, version=item.version, excerpt=item.summary, cited=item.cited) for item in found]

    @staticmethod
    def _state(case: SupportCase) -> str:
        return {
            CaseStatus.READY_FOR_REVIEW: f"Draft {case.draft_revision} is waiting for your review.",
            CaseStatus.ESCALATED: "The case is with a specialist.",
            CaseStatus.AUTO_HANDLED: "A reply is approved. It has not been sent, because this workspace has no delivery channel.",
            CaseStatus.RESOLVED: "The case is resolved.",
        }.get(case.status, f"Status: {case.status.value.replace('_', ' ').lower()}.")

    def _summarize(self, case, messages, _agent) -> CopilotResponse:
        flow = case.agent_result.workflow
        customer = [item for item in messages if item.kind == "CUSTOMER"]
        lines = [f"Customer goal: {flow.customer_goal or TOPIC.get(case.agent_result.intent, 'not identified')}."]
        if customer:
            lines.append(f"First message: “{customer[0].content[:220]}”")
        if len(customer) > 1:
            lines.append(f"Latest of {len(customer)} messages: “{customer[-1].content[:220]}”")
        if flow.attempted_steps:
            lines.append(f"Already tried: {'; '.join(flow.attempted_steps)}.")
        if flow.corrections:
            lines.append(f"Changed: {'; '.join(flow.corrections)}.")
        if flow.conflicts:
            lines.append(f"Conflicting: {'; '.join(flow.conflicts)}.")
        if flow.missing_information:
            lines.append(f"Not known: {'; '.join(flow.missing_information)}.")
        lines.append(self._state(case))
        return self._reply(case, "summarize", "\n".join(lines))

    def _explain_escalation(self, case, _messages, _agent) -> CopilotResponse:
        flow = case.agent_result.workflow
        if case.status != CaseStatus.ESCALATED and flow.decision != "HUMAN_REVIEW":
            return self._reply(case, "explain_escalation", f"This case is not escalated. {flow.decision_summary} {self._state(case)}")
        by_person = flow.decision != "HUMAN_REVIEW"
        lines = ["A person sent this case to a specialist. The agent had not asked for that." if by_person else flow.decision_summary]
        labels = {"fact": "Observed", "rule": "Rule", "policy": "Policy", "missing": "Not known"}
        lines += [f"{labels[item.kind]}: {item.text}" for item in flow.decision_factors]
        lines.append(f"Risk: {flow.risk_level}.")
        cited = {item.source_id for item in flow.decision_factors}
        return self._reply(case, "explain_escalation", "\n".join(lines), sources=[item for item in self._policies(case) if item.id in cited])

    def _find_policy(self, case, _messages, _agent) -> CopilotResponse:
        sources = self._policies(case)
        if not sources:
            return self._reply(case, "find_policy", f"{NO_POLICY} A person should decide how to answer.")
        used = sum(item.cited for item in sources)
        noun = "statement matches" if len(sources) == 1 else "statements match"
        return self._reply(case, "find_policy", f"{len(sources)} policy {noun} this case; the current draft uses {used}. These are fictional demo policies.", sources=sources)

    def _next_step(self, case, _messages, _agent) -> CopilotResponse:
        flow = case.agent_result.workflow
        if case.status == CaseStatus.RESOLVED:
            return self._reply(case, "next_step", "Nothing is needed. The case is resolved, and a new customer message will reopen it.")
        if case.status == CaseStatus.AUTO_HANDLED:
            return self._reply(case, "next_step", "Mark the case resolved, or add the customer's next message. The approved reply has not been sent.")
        owners = {"customer": "Customer", "reviewer": "Your team", "system": "System"}
        lines = [f"{number}. {owners[item.owner]}: {item.action} ({item.condition[:1].lower() + item.condition[1:]})"
                 for number, item in enumerate(flow.resolution_plan, start=1)]
        return self._reply(case, "next_step", "\n".join([self._state(case), *lines]))

    def _draft_reply(self, case, messages, agent_factory) -> CopilotResponse:
        """Draft again from the same conversation. The stored draft and its approval are not touched."""
        agent: SupportAgent = agent_factory()
        customer = [item.content for item in messages if item.kind == "CUSTOMER"] or [case.customer_message]
        flows = [item.workflow_result for item in messages if item.provenance == "agent_proposal" and item.workflow_result]
        earlier = flows[:len(customer) - 1]
        previous = earlier[-1] if earlier else None
        result = agent.handle(
            customer[-1], conversation_history=customer[:-1][-12:], previous_intent=previous.get("primary_intent") if previous else None,
            previous_confidence=case.agent_result.intent_confidence if previous else None,
            clarification_rounds=sum(item.get("decision") == "NEEDS_CLARIFICATION" for item in earlier),
            previously_escalated=bool(previous and previous.get("decision") == "HUMAN_REVIEW"),
            asked_questions=[question for item in earlier for question in item.get("clarifying_questions", [])])
        flow = result.workflow
        from_policy = flow.model_version in {"DeterministicResponseGenerator", "FallbackResponseGenerator"}
        same = result.draft_response.strip() == case.agent_result.draft_response.strip()
        if flow.degraded:
            text = "The language model could not produce a usable draft. This reply comes from approved policy instead."
        elif same:
            text = "This is the same as the current draft." + (" Without a language model, replies come from approved policy and do not vary." if from_policy else "")
        else:
            text = "Here is a new draft. It is not saved until you add it to the case."
        used = set(flow.citations)
        sources = [CopilotSource(id=item.id, title=item.title or item.id, version=item.version, excerpt=item.summary, cited=True)
                   for item in flow.evidence if item.id in used]
        failed = [item.detail for item in flow.validation_checks if not item.passed]
        return self._reply(case, "draft_reply", text, sources=sources, answered_by="policy_composer" if from_policy else flow.model_version,
                           suggestion=CopilotSuggestion(reply=result.draft_response, same_as_current=same, failed_checks=failed))
