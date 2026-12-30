from src.generation.models import GenerationInput, GenerationResult
from src.generation.prompts import SYSTEM_PROMPT, build_generation_prompt
from src.generation.provider import LLMProvider
from src.generation.response_cleaner import clean_model_response
from src.generation.response_guard import unsafe_reason
from src.generation.errors import ProviderError

class ResponseGenerator:
    """Generates safe customer-support responses."""

    DETERMINISTIC_RESPONSES = {
        "order_status": (
            "You can check your latest order status and tracking information "
            "in your order details. If you need further assistance, please "
            "contact support."
        ),
        "delivery_late": (
            "Sorry your delivery is taking longer than expected. Please "
            "check the latest tracking information in your order details, "
            "and contact support if you need further assistance."
        ),
        "delivery_promise": (
            "Sorry the expected delivery time was missed. Please check the "
            "latest order and tracking information, and contact support "
            "for further assistance."
        ),
        "prime_membership": (
            "For Prime membership questions, please check your membership "
            "details in your account or contact support for account-specific "
            "assistance."
        ),
    }

    def __init__(self, provider: LLMProvider | None):
        self.provider = provider

    def generate(self, data: GenerationInput) -> GenerationResult:
        """
        Generate a response using the configured LLM provider.

        Historical examples are supplied as grounding evidence.
        """

        user_prompt = build_generation_prompt(data)

        try:
            response = clean_model_response(self.provider.generate(system_prompt=SYSTEM_PROMPT, user_prompt=user_prompt))
        except ProviderError:
            return GenerationResult(self._safe_fallback(data.customer_message, data.intent, data.conversation_history), "FallbackResponseGenerator", False, "provider_unavailable")
        blocked = unsafe_reason(response)
        if blocked:
            return GenerationResult(self._safe_fallback(data.customer_message, data.intent, data.conversation_history), "FallbackResponseGenerator", False, blocked)

        return GenerationResult(
            draft_response=response,
            model=type(self.provider).__name__,
            grounded=False,
        )

    def generate_deterministic(
        self,
        *,
        customer_message: str,
        intent: str,
        historical_response: str,
    ) -> GenerationResult:
        """
        Produce a fast response without calling an LLM.

        Historical responses are used only as evidence that the intent has
        historical support. They are NEVER reused as response text because
        they may contain customer-specific actions, identifiers, links,
        account information, or claims about actions taken for another
        customer.
        """

        has_historical_evidence = bool(
            historical_response and historical_response.strip()
        )

        response = self.DETERMINISTIC_RESPONSES.get(intent)

        if not response or not has_historical_evidence:
            response = self._safe_fallback(customer_message, intent)

        return GenerationResult(
            draft_response=response,
            model="DeterministicResponseGenerator",
            grounded=False,
        )

    def generate_fallback(
        self,
        *,
        customer_message: str,
        intent: str = "unknown",
        conversation_history: list[str] | None = None,
    ) -> GenerationResult:
        """
        Produce a conservative response when AI generation is not safe.
        """

        response = self._safe_fallback(customer_message, intent, conversation_history)

        return GenerationResult(
            draft_response=response,
            model="FallbackResponseGenerator",
            grounded=False,
        )

    @staticmethod
    def _safe_fallback(customer_message: str, intent: str = "unknown",
                       conversation_history: list[str] | None = None) -> str:
        """
        Return a conservative response when there is insufficient evidence.

        The response intentionally avoids claims about orders, accounts,
        tracking, refunds, or completed actions.
        """

        prior = (" ".join(conversation_history or []) + " " + customer_message).lower()
        if intent == "account_or_access":
            if "recovery" in prior or "reset" in prior:
                return "I understand you still cannot sign in after trying account recovery. Please do not share passwords or one-time codes here; a support specialist can help review the access issue securely."
            return "I understand you cannot sign in. Have you tried the account recovery option shown on the sign-in page? Please do not share passwords or one-time codes here; a support specialist can help if that does not work."
        if intent == "delivered_not_received":
            if "checked" in prior or "neighbor" in prior:
                return "I understand the package is still missing after the checks you described. A support specialist should review the delivery with you; please avoid posting private order details here."
            return "I understand tracking says delivered but you have not received the package. Have you checked the delivery location and whether someone at the address accepted it? A support specialist can help investigate if it is still missing."
        if intent == "return_or_refund":
            return "I understand you need help with a return or refund. Has the return already been submitted, or are you asking how to start one? A support specialist can review your account-specific options."
        if intent == "payment_or_charge":
            return "I understand you are concerned about a charge. Please do not share full payment details here; a billing specialist can review the transaction securely."
        if intent == "missing_or_wrong_item":
            return "I understand an item was missing or different from what you expected. Please check the items listed in your order details; a support specialist can help review what arrived."
        if intent == "damaged_item_or_package":
            return "I understand the item or package arrived damaged. Could you describe the damage? A support specialist can review the available options with you."
        if intent in {"order_status", "delivery_late", "delivery_promise"}:
            return "I understand you need an update on your delivery. Please check the latest status in your order details; if it is still unclear, a support specialist can review it with you."
        return "I want to make sure we address the right issue. Could you share what happened and what outcome you need? A support specialist can review the details with you."
