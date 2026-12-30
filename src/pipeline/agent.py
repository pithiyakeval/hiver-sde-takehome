"""Bounded support agent: understand, plan, retrieve, assess, decide, generate, validate."""

from dataclasses import dataclass
from hashlib import sha256
import time
from uuid import uuid4

from src.escalation.policy import EscalationDecision, EscalationPolicy
from src.generation.composer import LOCALIZED, HANDOFF, TOPIC, compose
from src.generation.errors import ProviderError, TruncatedOutputError
from src.generation.generator import ResponseGenerator
from src.generation.models import RetrievedExample
from src.generation.reply_validator import Check, validate_reply
from src.generation.response_policy import ResponsePolicy
from src.generation.structured_reply import PROMPT_VERSION, SYSTEM_PROMPT, InvalidDraft, build_prompt, parse_draft
from src.intents.llm_classifier import INTENT_ALIASES
from src.intents.models import IntentPrediction
from src.intents.signals import detect_intents
from src.knowledge.policies import Policy, PolicyLibrary, get_policy_library
from src.knowledge.synthetic_orders import SyntheticOrderLookup, VerifiedSyntheticFact
from src.knowledge.case_actions import RecordedAction
from src.pipeline.conversation import Understanding, redact, remaining_steps, understand
from src.pipeline.workflow import DecisionFactor, EvidenceReference, NextStep, StageRecorder, ValidationCheck, WorkflowResult
from src.retrieval.tfidf_retriever import TfidfRetriever

SENSITIVE_INTENTS = {"delivered_not_received", "return_or_refund", "account_or_access", "payment_or_charge"}
COMPOSER = "DeterministicResponseGenerator"
FALLBACK = "FallbackResponseGenerator"
POLICY_VERSION = "decision-policy-v2"


@dataclass(frozen=True)
class AgentTiming:
    classification_ms: float
    retrieval_ms: float
    generation_ms: float
    escalation_ms: float
    total_ms: float


@dataclass(frozen=True)
class AgentResult:
    customer_message: str
    intent: str
    intent_confidence: float
    classification_reason: str
    retrieved_examples: list[RetrievedExample]
    draft_response: str
    generation_model: str
    grounded: bool
    escalation: EscalationDecision
    timing: AgentTiming
    workflow: WorkflowResult | None = None


@dataclass
class Decision:
    outcome: str
    code: str
    reason: str
    factors: list[DecisionFactor]

    @property
    def escalate(self) -> bool:
        return self.outcome == "HUMAN_REVIEW"


@dataclass
class Draft:
    reply: str
    model: str
    citations: list[str]
    questions: list[str]
    checks: list[Check]
    degraded_reason: str | None = None

    @property
    def problems(self) -> list[str]:
        return [check.detail for check in self.checks if not check.passed]


class SupportAgent:
    """Runs one bounded pass per customer turn. At most one correction pass is allowed."""

    def __init__(
        self,
        classifier,
        retriever: TfidfRetriever,
        generator: ResponseGenerator,
        escalation_policy: EscalationPolicy,
        response_policy: ResponsePolicy,
        retrieval_top_k: int = 3,
        policies: PolicyLibrary | None = None,
        order_lookup: SyntheticOrderLookup | None = None,
    ):
        self.classifier = classifier
        self.retriever = retriever
        self.generator = generator
        self.escalation_policy = escalation_policy
        self.response_policy = response_policy
        self.retrieval_top_k = retrieval_top_k
        self.policies = policies or get_policy_library()
        self.order_lookup = order_lookup or SyntheticOrderLookup(enabled=False)

    # ------------------------------------------------------------------ graph

    def handle(self, customer_message: str, conversation_history: list[str] | None = None,
               previous_intent: str | None = None, previous_confidence: float | None = None,
               clarification_rounds: int = 0, previously_escalated: bool = False,
               asked_questions: list[str] | None = None, workspace_id: str | None = None,
               previous_actions: list[RecordedAction] | None = None) -> AgentResult:
        started = time.perf_counter()
        history = list(conversation_history or [])
        run = StageRecorder()
        correction = "none"

        with run.stage("intake") as stage:
            message, redacted = redact(customer_message)
            stage["outcome"] = f"Masked {', '.join(item.replace('_', ' ') for item in redacted)}" if redacted else "No personal data patterns found"

        with run.stage("understand") as stage:
            u = understand(message, history, previous_intent, previous_confidence, self._classify)
            also = f"; also {', '.join(TOPIC[item] for item in u.secondary_intents)}" if u.secondary_intents else ""
            stage["outcome"] = f"{'Issue changed to' if u.intent_changed else 'Customer needs help with'} {TOPIC[u.primary_intent]}{also}"

        with run.stage("plan") as stage:
            policies = [policy for intent in [u.primary_intent, *u.secondary_intents] if (policy := self.policies.for_intent(intent))]
            policies = list(dict.fromkeys(policies))
            verified_orders = self.order_lookup.lookup(workspace_id, " ".join([*history, message]))
            stage["outcome"] = (f"Check {', '.join(policy.id for policy in policies)}, then clarify, draft or escalate" if policies else "No matching policy; route to a person") + (f"; {len(verified_orders)} scoped synthetic order record" if verified_orders else "")

        with run.stage("retrieve") as stage:
            examples = self._search(message)
            if history and max((item.similarity for item in examples), default=0.0) < 0.25:
                # One purposeful retry: short follow-ups lack the words that describe the issue.
                retried = self._search(f"{history[0]} {message}")
                if max((item.similarity for item in retried), default=0.0) > max((item.similarity for item in examples), default=0.0):
                    examples, correction = retried, "retrieval"
            stage["outcome"] = f"{len(policies)} approved {'policy' if len(policies) == 1 else 'policies'}, {len(examples)} past examples" + (" (searched again with earlier context)" if correction == "retrieval" else "")

        with run.stage("assess") as stage:
            policy = policies[0] if policies and u.primary_intent in policies[0].intents else None
            missing = [item for item in policy.required_information if item.key not in u.details] if policy and not u.says_resolved else []
            if u.primary_intent == "other_or_unclear" and clarification_rounds:
                missing = []
            similarities = [item.similarity for item in examples]
            mode = self.response_policy.decide(intent=u.primary_intent, confidence=u.confidence, retrieval_similarities=similarities, has_approved_policy=policy is not None)
            stage["outcome"] = f"{len(u.details) + len(u.attempted)} details known, {len(missing)} missing" + (f", {len(u.conflicts)} conflicting" if u.conflicts else "")

        with run.stage("decide") as stage:
            unasked = [item for item in missing if item.question not in (asked_questions or [])]
            decision = self._decide(u, policy, missing, unasked, similarities, clarification_rounds, previously_escalated)
            stage["outcome"] = decision.outcome.replace("_", " ").capitalize()

        with run.stage("generate") as stage:
            asked = [] if decision.code in {"still_unclear", "details_still_missing"} else unasked[:1]
            draft = self._draft(u, history, policies, policy, decision, asked, mode)
            stage["outcome"] = "Composed from approved policy" if draft.model in {COMPOSER, FALLBACK} else f"Drafted by {draft.model}"
            if draft.degraded_reason:
                stage["status"] = "failed"
                stage["outcome"] = "Model unavailable; safe policy reply prepared instead" if draft.degraded_reason == "model_unavailable" else "Model returned an unusable draft"

        with run.stage("validate") as stage:
            if not draft.checks:
                draft.checks = validate_reply(draft.reply, u, policies, decision.outcome)
            failed = [check.name for check in draft.checks if not check.passed]
            stage["outcome"] = f"{len(draft.checks) - len(failed)} of {len(draft.checks)} checks passed"
            if failed:
                stage["status"] = "failed"

        original_problems = draft.problems
        blocked = False
        needs_correction = bool(original_problems) or draft.degraded_reason == "invalid_structure"
        if not needs_correction:
            run.skip("correct", "Not needed")
        else:
            with run.stage("correct") as stage:
                rejected_model = draft.model
                retry_model = correction == "none" and draft.degraded_reason != "model_unavailable" and rejected_model not in {COMPOSER, FALLBACK}
                if retry_model:
                    correction = "draft"
                    draft = self._draft(u, history, policies, policy, decision, asked, mode, original_problems or ["Return only the required JSON object."])
                    draft.checks = draft.checks or validate_reply(draft.reply, u, policies, decision.outcome)
                if draft.problems or draft.degraded_reason:
                    blocked = bool(draft.problems or original_problems)
                    reason = draft.degraded_reason
                    draft = self._compose(u, policy, decision, asked, FALLBACK)
                    draft.degraded_reason = reason or "draft_rejected"
                    draft.checks = validate_reply(draft.reply, u, policies, decision.outcome)
                    stage["outcome"] = "Model draft rejected; safe policy reply used"
                else:
                    stage["outcome"] = "Second draft passed all checks"
                if draft.problems:
                    stage["status"] = "failed"

        with run.stage("final_gate") as stage:
            if blocked or draft.problems:
                problem = (original_problems or draft.problems)[0]
                decision = Decision("HUMAN_REVIEW", "generation_blocked", f"The model's draft failed a safety or quality check: {problem}.",
                                    [DecisionFactor(kind="rule", text=f"Draft check failed: {problem}"), *decision.factors][:4])
            elif draft.degraded_reason and not decision.escalate:
                reason = "The language model was unavailable, so a person should review this policy-based reply." if draft.degraded_reason == "model_unavailable" else "The language model did not return a usable draft, so a person should review this policy-based reply."
                decision = Decision("HUMAN_REVIEW", "model_unavailable" if draft.degraded_reason == "model_unavailable" else "model_output_invalid", reason,
                                    [DecisionFactor(kind="rule", text=reason), *decision.factors][:4])
            stage["outcome"] = decision.outcome

        timing = AgentTiming(
            classification_ms=run.duration("intake", "understand"), retrieval_ms=run.duration("plan", "retrieve"),
            generation_ms=run.duration("generate", "validate", "correct"), escalation_ms=run.duration("assess", "decide", "final_gate"),
            total_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        workflow = self._workflow(u, history, redacted, policies, policy, missing, examples, decision, draft, run, correction, original_problems, verified_orders, previous_actions or [])
        return AgentResult(
            customer_message=message, intent=u.primary_intent, intent_confidence=u.confidence,
            classification_reason=u.intent_reason, retrieved_examples=examples,
            draft_response=draft.reply, generation_model=draft.model, grounded=False,
            escalation=EscalationDecision(decision.escalate, decision.reason, "policy_pass" if decision.outcome == "DRAFT_READY" else decision.code),
            timing=timing, workflow=workflow,
        )

    # ------------------------------------------------------------------ nodes

    def _classify(self, text: str) -> IntentPrediction:
        prediction = self.classifier.predict(text)
        intent = INTENT_ALIASES.get(prediction.intent, prediction.intent)
        return IntentPrediction(intent if intent in TOPIC else "other_or_unclear", prediction.confidence, prediction.reason)

    def _search(self, query: str) -> list[RetrievedExample]:
        rows = self.retriever.search(query, top_k=self.retrieval_top_k)
        return [RetrievedExample(customer_text=row["customer_text"], historical_response=row["amazonhelp_text"], similarity=float(row["similarity"]))
                for _, row in rows.iterrows()]

    def _decide(self, u: Understanding, policy: Policy | None, missing: list, unasked: list, similarities: list[float],
                rounds: int, previously_escalated: bool) -> Decision:
        """Deterministic routing. The model has no say in this."""
        facts = self._fact_factors(u)
        policy_factor = [DecisionFactor(kind="policy", text=f"{policy.id} v{policy.version}: {policy.statements[-1].text}", source_id=policy.statements[-1].id)] if policy else []
        critical = [item for item in missing if item.critical]
        missing_factor = [DecisionFactor(kind="missing", text=item.label) for item in (critical or missing)[:1]]

        def human(code: str, reason: str, rule: str) -> Decision:
            return Decision("HUMAN_REVIEW", code, reason, [*facts[:1], DecisionFactor(kind="rule", text=rule), *policy_factor, *missing_factor][:4])

        if u.injection:
            return human("prompt_injection_suspected", "The message tries to change the agent's instructions, so a person should read it.",
                         "Text that addresses the agent's instructions is treated as data and always sent to a person")
        if u.says_resolved:
            return Decision("HUMAN_REVIEW" if previously_escalated else "DRAFT_READY", "customer_confirms_resolved", "The customer says the issue is resolved. A closing reply is ready to review.",
                            [*facts[:2], DecisionFactor(kind="rule", text="No further troubleshooting is needed when the customer confirms the fix")][:4])
        rule = self.escalation_policy.decide(intent=u.primary_intent, intent_confidence=u.confidence, retrieval_similarities=similarities,
                                             customer_message=u.message, has_approved_policy=policy is not None)
        if rule.reason_code in {"other_unclear", "low_confidence"}:
            # Risk wording must still count when the topic itself is unclear.
            risk = self.escalation_policy.decide(intent="order_status", intent_confidence=1.0, retrieval_similarities=[1.0], customer_message=u.message, has_approved_policy=True)
            rule = risk if risk.should_escalate else rule
        if rule.reason_code in {"financial_security_risk", "repeated_unresolved", "long_pending_refund", "delivered_not_received"}:
            wording = {
                "financial_security_risk": ("The customer reports a charge or security problem that only a specialist can review.", "Charges, fraud and authorisation issues always go to a person"),
                "repeated_unresolved": ("The customer says this issue is repeated or still unresolved.", "Repeated or prolonged issues go to a person"),
                "long_pending_refund": ("The customer has been waiting for a refund that the agent cannot verify.", "Overdue refunds go to a person"),
                "delivered_not_received": ("Tracking says delivered, but the customer has not received the parcel.", "Deliveries marked complete but not received go to a person"),
            }[rule.reason_code]
            return human(rule.reason_code, *wording)
        if u.language != "en" and u.primary_intent != "other_or_unclear" or u.language not in {"en", "und"}:
            return human("language_review", "The reply is not in English, so a fluent person should check it before use.", "Replies in other languages need a fluent reviewer")
        if u.primary_intent == "other_or_unclear" or rule.reason_code in {"other_unclear", "low_confidence"}:
            if rounds or previously_escalated:
                return human("still_unclear", "The request is still unclear after a clarifying question.", "One clarifying question is allowed before a person takes over")
            return Decision("NEEDS_CLARIFICATION", "unclear_request", "The message does not say what the customer needs, so the reply asks instead of guessing.",
                            [*facts[:1], *missing_factor, DecisionFactor(kind="rule", text="Unclear requests get one clarifying question before a person takes over"), *policy_factor][:4])
        exhausted = bool(policy and policy.customer_steps and not remaining_steps(u, policy))
        used_up = ("troubleshooting_exhausted", "The customer has already taken every approved self-service step, and the issue continues.",
                   "When approved steps are used up, a person takes over instead of repeating advice")
        if exhausted and u.turn > 1 and u.primary_intent in SENSITIVE_INTENTS and not u.conflicts:
            return human(*used_up)
        if previously_escalated:
            return human("already_escalated", "This case is already with a person. The new message has been added for them.", "An escalated case stays with a person until they resolve it")
        if rule.should_escalate and not (u.conflicts and u.primary_intent not in SENSITIVE_INTENTS):
            return human(rule.reason_code, f"{HANDOFF.get(u.primary_intent, 'a person needs to review this request')[:1].upper()}{HANDOFF.get(u.primary_intent, 'a person needs to review this request')[1:]}.",
                         "Account, refund and billing requests need a person to verify the customer's details")
        if "a person to speak to" in u.requested:
            return human("person_requested", "The customer asked to speak to a person.", "A request for a person is always honoured")
        if u.conflicts:
            earlier, later = u.conflicts[-1]
            return Decision("NEEDS_CLARIFICATION", "conflicting_information", "The customer's messages disagree, so the reply asks which one is right.",
                            [DecisionFactor(kind="fact", text=f"Turn {earlier.turn}: {earlier.value}", source_id=f"customer-turn-{earlier.turn}"),
                             DecisionFactor(kind="fact", text=f"Turn {later.turn}: {later.value}", source_id=f"customer-turn-{later.turn}"),
                             DecisionFactor(kind="rule", text="Conflicting facts are clarified before advice is given")])
        remedy = [item for item in u.requested if item in {"a refund", "a replacement", "a cancellation"}]
        if remedy and not critical:
            return human("remedy_requires_review", f"The customer is asking for {' and '.join(remedy)}, which only a specialist can approve.",
                         "Refunds, replacements and cancellations are never promised by the agent")
        if critical and critical[0] not in unasked:
            return human("details_still_missing", f"The customer was asked once, but this is still missing: {critical[0].label[:1].lower()}{critical[0].label[1:]}.",
                         "The same question is not asked twice; a person takes over")
        if critical:
            return Decision("NEEDS_CLARIFICATION", "missing_information", f"One detail is needed first: {critical[0].label[:1].lower()}{critical[0].label[1:]}.",
                            [*facts[:2], *missing_factor, *policy_factor][:4])
        if exhausted and u.primary_intent not in {"missing_or_wrong_item", "damaged_item_or_package"}:
            if unasked and not u.still_failing:
                return Decision("NEEDS_CLARIFICATION", "missing_information", f"One detail is needed first: {unasked[0].label[:1].lower()}{unasked[0].label[1:]}.",
                                [*facts[:2], *missing_factor, *policy_factor][:4])
            return human(*used_up)
        return Decision("DRAFT_READY", "draft_requires_review",
                        f"Approved policy {policy.id} covers this request, and no rule requires a specialist." if policy else "A draft is ready to review.",
                        [*facts[:2], *policy_factor, *missing_factor][:4])

    @staticmethod
    def _fact_factors(u: Understanding) -> list[DecisionFactor]:
        latest = sorted([*u.attempted.values(), *u.details.values()], key=lambda fact: -fact.turn)
        attempted = set(u.attempted)
        factors = [DecisionFactor(kind="fact", text=f"Customer {fact.value}: “{fact.quote}”" if fact.key in attempted else f"Customer reports {fact.value}: “{fact.quote}”",
                                  source_id=f"customer-turn-{fact.turn}") for fact in latest[:2]]
        if not factors:
            factors = [DecisionFactor(kind="fact", text=f"Customer wrote: “{u.message[:140]}”", source_id=f"customer-turn-{u.turn}")]
        return factors

    def _compose(self, u: Understanding, policy: Policy | None, decision: Decision, asked: list, model: str = COMPOSER) -> Draft:
        composed = compose(u, decision.outcome, policy, self.policies, asked, decision.code)
        return Draft(composed.reply, model, composed.citations, composed.questions, [])

    def _draft(self, u: Understanding, history: list[str], policies: list[Policy], policy: Policy | None,
               decision: Decision, asked: list, mode, problems: list[str] | None = None) -> Draft:
        provider = self.generator.provider
        simple = mode.mode == ResponsePolicy.DETERMINISTIC and u.turn == 1 and not u.secondary_intents
        uncertain = u.primary_intent == "other_or_unclear" or u.confidence < ResponsePolicy.MIN_LLM_CONFIDENCE and u.turn == 1
        # With no recognisable topic a model tends to invent one, so ask the approved question instead.
        vague = decision.outcome == "NEEDS_CLARIFICATION" and not detect_intents(" ".join([*history, u.message]))
        # The safety checks read English, so supported languages use approved translations, not unchecked model text.
        translated = u.language in LOCALIZED
        if provider is None or simple or vague or translated or uncertain or u.injection or u.conflicts or u.says_resolved:
            return self._compose(u, policy, decision, asked)
        name = getattr(getattr(provider, "config", None), "model", None) or getattr(provider, "model", None) or type(provider).__name__
        prompt = build_prompt(u, history, policies, decision.outcome, asked[0].question if asked else None, problems)
        try:
            if getattr(provider, "structured", False):
                output = parse_draft(provider.generate_json(SYSTEM_PROMPT, prompt, self.schema()), {statement.id for item in policies for statement in item.statements})
                reply, citations = output.customer_reply, output.evidence_refs
            else:
                reply, citations = provider.generate(SYSTEM_PROMPT, prompt), []
        except (ProviderError, InvalidDraft) as exc:
            draft = self._compose(u, policy, decision, asked, FALLBACK if isinstance(exc, ProviderError) else name)
            draft.degraded_reason = "truncated_output" if isinstance(exc, TruncatedOutputError) else "model_unavailable" if isinstance(exc, ProviderError) else "invalid_structure"
            return draft
        questions = [part.strip() for part in reply.replace("?", "?\n").splitlines() if part.strip().endswith("?")]
        return Draft(reply, name, citations, questions, [])

    @staticmethod
    def schema() -> dict:
        from src.generation.structured_reply import DraftOutput
        return DraftOutput.model_json_schema()

    # ------------------------------------------------------------------ record

    def _workflow(self, u: Understanding, history: list[str], redacted: list[str], policies: list[Policy], policy: Policy | None,
                  missing: list, examples: list[RetrievedExample], decision: Decision, draft: Draft,
                  run: StageRecorder, correction: str, rejected: list[str], verified_orders: list[VerifiedSyntheticFact],
                  previous_actions: list[RecordedAction]) -> WorkflowResult:
        cited = set(draft.citations)
        first_turn = u.turn - len(history)
        evidence = [EvidenceReference(id="customer-message" if number == u.turn else f"customer-turn-{number}", source_type="customer_message",
                                      title=f"Customer message {number}", turn=number, summary=text[:300],
                                      limitation="Reported by the customer; no account or order system was checked")
                    for number, text in reversed(list(enumerate([*history, u.message], start=first_turn)))]
        for item in policies:
            for statement in item.statements:
                evidence.append(EvidenceReference(id=statement.id, source_type="approved_policy", title=item.title, version=item.version,
                                                  summary=statement.text, similarity=self.policies.relevance(item, " ".join([*history, u.message])),
                                                  cited=statement.id in cited,
                                                  limitation="Fictional demo policy; supports general guidance, not facts about this customer"))
        for example in examples:
            fingerprint = sha256((example.customer_text + "\n" + example.historical_response).encode()).hexdigest()[:12]
            evidence.append(EvidenceReference(id=f"historical-{fingerprint}", source_type="historical_example", title="Past conversation",
                                              version=getattr(self.retriever, "index_version", None), summary=example.customer_text[:180], similarity=example.similarity,
                                              limitation="Example of a past conversation; cannot establish facts or actions for this customer"))
        for fact in verified_orders:
            evidence.append(EvidenceReference(id=fact.evidence_id, source_type="verified_synthetic_order",
                                              title=f"Fictional order {fact.reference}", version=fact.version,
                                              summary=f"Fixture status: {fact.status}; last event: {fact.last_event}",
                                              limitation="Authorized demo fixture only; not a live order or customer account"))
        for action in previous_actions[-6:]:
            evidence.append(EvidenceReference(id=action.evidence_id, source_type="case_event",
                                              title="Recorded case action", summary=f"{action.label} (actor: {action.actor})",
                                              limitation="Internal audit event only; approval or recorded text does not prove customer delivery"))

        plan: list[NextStep] = []
        if draft.questions:
            plan.append(NextStep(action=f"Answer: {draft.questions[0]}", owner="customer", condition="After the reply is approved and sent"))
        if policy and not u.says_resolved:
            for step in remaining_steps(u, policy):
                plan.append(NextStep(action=step.text[:1].upper() + step.text[1:], owner="customer", condition=f"Supported by {step.statement}"))
        if decision.escalate and policy:
            plan.append(NextStep(action=policy.human_only, owner="reviewer", condition="Verify the customer and check the live system first"))
        elif u.says_resolved:
            plan.append(NextStep(action="Mark the case resolved", owner="reviewer", condition="After the closing reply is approved"))
        plan.append(NextStep(action="Check, edit and approve the reply" if not decision.escalate else "Write or confirm the reply to the customer",
                             owner="reviewer", condition="Required before any reply is used"))

        requested = f" and is asking for {' and '.join(u.requested)}" if u.requested else ""
        verb = "Confirm the issue is resolved" if u.says_resolved else f"Get help with {TOPIC[u.primary_intent]}"
        goal = verb + "".join(f", and with {TOPIC[item]}" for item in u.secondary_intents) + requested
        attempted_facts = [f"Turn {fact.turn}: customer {fact.value}" for fact in u.attempted.values()]
        detail_facts = [f"Turn {fact.turn}: {fact.value}" for fact in u.details.values()]
        notes = [f"Known for: {u.duration}"] if u.duration else []
        if u.frustrated:
            notes.append("The customer sounds frustrated")
        if draft.degraded_reason:
            notes.append("No model-written draft is shown; this text comes from approved policy")
        risk = "high" if decision.code in {"prompt_injection_suspected", "financial_security_risk"} or u.primary_intent in SENSITIVE_INTENTS else "medium" if decision.escalate else "low"
        signals = [name for name, present in {
            "account_or_fulfillment_action_requires_human": u.primary_intent in SENSITIVE_INTENTS,
            "possible_prompt_injection": u.injection, "customer_frustrated": u.frustrated,
        }.items() if present]
        return WorkflowResult(
            version="2.0", trace_id=uuid4().hex, case_summary=u.message[:240], language=u.language, redacted_entities=redacted,
            goal="Prepare a safe, reviewable customer-support reply", customer_goal=goal,
            primary_intent=u.primary_intent, secondary_intents=u.secondary_intents, intents=[u.primary_intent, *u.secondary_intents],
            observed_facts=[f"Customer reports: {u.message[:300]}", *attempted_facts, *detail_facts],
            missing_information=[item.label for item in missing] + ["Live account and order status (the agent cannot see it)"],
            evidence=evidence,
            uncertainty=["Past conversations do not verify this customer's situation", "Intent confidence is not calibrated"],
            risk_signals=signals, risk_level=risk, decision=decision.outcome, reason_codes=[decision.code],
            decision_summary=decision.reason, next_steps=[item.action for item in plan], resolution_plan=plan,
            customer_reply=draft.reply, citations=draft.citations,
            claim_validation="blocked" if decision.code == "generation_blocked" else "passed",
            model_version=draft.model, prompt_version=PROMPT_VERSION if draft.model not in {COMPOSER, FALLBACK} else "composer-v2",
            policy_version=POLICY_VERSION, stages=run.stages, turn=u.turn, previous_intent=u.previous_intent, intent_changed=u.intent_changed,
            attempted_steps=[fact.value for fact in u.attempted.values()], corrections=u.corrections,
            conflicts=[f"Turn {a.turn}: {a.value}; turn {b.turn}: {b.value}" for a, b in u.conflicts],
            clarifying_questions=draft.questions, decision_factors=decision.factors,
            validation_checks=[ValidationCheck(name=check.name, passed=check.passed, detail=check.detail) for check in draft.checks],
            correction_used=correction, degraded=bool(draft.degraded_reason), degraded_reason=draft.degraded_reason, rejected_draft_problems=rejected, internal_notes=notes,
            verified_facts=[f"Synthetic order {fact.reference}: {fact.status}; {fact.last_event}" for fact in verified_orders]
                           + [f"Recorded case action: {action.label}" for action in previous_actions[-6:]],
        )
