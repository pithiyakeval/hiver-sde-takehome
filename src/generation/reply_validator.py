"""Deterministic checks a customer reply must pass before it can be reviewed.

These catch known unsafe patterns. They do not prove that a reply is correct.
"""

import re
from dataclasses import dataclass

from src.generation.response_guard import unsafe_reason
from src.knowledge.policies import Policy
from src.pipeline.conversation import Understanding, looks_like

_NEGATION = re.compile(r"\b(?:don't|do not|never|not|avoid|without|no)\b[^.?!]{0,60}$", re.I)
_SECRET_REQUEST = re.compile(r"\b(?:send|share|provide|give|tell|confirm|reply with|enter|include)\b[^.?!]{0,40}\b(?:password|passcode|pin|one[- ]time code|otp|verification code|security code|cvv|card (?:number|details)|bank details)\b", re.I)
_LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io)\b|\+?\d[\d\s().-]{8,}\d", re.I)
_TIME_OR_MONEY = re.compile(r"[$€£₹]\s?\d[\d.,]*|\b\d+(?:\s?[-–]\s?\d+)?\s?(?:%|percent|minutes?|hours?|(?:business |working )?days?|weeks?|months?)\b|\b(?:tomorrow|tonight|shortly|by (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|within (?:a|an|the|\w+) \w+)\b", re.I)
_NOT_DONE = re.compile(r"\b(?:your|the) (?:order|refund|payment|return|account|charge)\b[^.?!]{0,40}\b(?:hasn't|has not|wasn't|was not|isn't|is not) (?:yet )?(?:been )?(?:yet )?(?:processed|issued|approved|shipped|dispatched|refunded|verified|unlocked|completed)\b", re.I)
_HANDOVER = re.compile(r"\b(?:specialist|person|team|colleague|someone|escalat\w+)\b", re.I)
_LIVE_STATE = re.compile(r"\b(?:your|the) (?:order|package|parcel|refund|payment|account|delivery|return)\b[^.?!]{0,25}\b(?:has (?:been )?(?:shipped|dispatched|processed|issued|approved|unlocked|verified|cancelled)|is (?:on (?:its|the) way|in transit|out for delivery|being processed|approved|confirmed|unlocked|active))\b", re.I)
_ACTION = re.compile(r"\b(?:i|we)(?:'ll| will|'ve| have|'m| am|'re| are)\s+(?:now |already |just |going to |personally )?(?:check(?:ed|ing)?|look(?:ed|ing)? into|escalat\w+|investigat\w+|refund\w*|process\w*|cancel\w*|unlock\w*|reset\w*|contact\w*|forward\w*|arrang\w+|send(?:ing)?|sent|issu\w+|open(?:ed|ing)? a|creat\w+|flag\w*|restart\w*|replac\w*|ensur\w+|resolv\w+|notif\w+|connect\w*)\b", re.I)
# "A specialist will need to review this" describes a requirement; "they'll review it and let you know" is a promise.
_PROMISE = re.compile(r"\b(?:i|we|they|someone|specialists?|team|support)(?:'ll| will)\s+(?!need\b|have to\b|not\b|never\b)(?:\w+\s+){0,2}?(?:review|follow up|get back|reach out|contact|call|email|let you know|update you|be in touch|look (?:into|at)|check|investigate|help|fix|sort|resolve|confirm|decide|assist|handle|send|pass|share)\b|\b(?:and|to) (?:follow up with you|get back to you|let you know|keep you (?:posted|updated)|(?:arrange|organi[sz]e|issue|process|send) (?:a|an|your|the) (?:replacement|refund|return|new \w+))\b", re.I)
_OFFER = re.compile(r"\b(?:would you like me to|do you want me to|shall i|should i|i'd be happy to)[^.?!]{0,40}", re.I)
_TEAM_PROMISE = re.compile(r"\b(?:one of (?:our|the) )?(?:our |the )?(?:specialists?|agents?|representatives?|billing team|support team|team members?)\s+will\s+(?!need\b|have to\b|not\b|never\b)[^.?!]{0,75}\b(?:review|look into|check|investigate|follow up|get back|update|contact|call|email|let you know|resolve|fix|handle|assist)\b", re.I)
_UNVERIFIED_PAYMENT_OUTCOME = re.compile(r"\b(?:pending (?:amount|charge|payment)|(?:the|your) (?:refund|charge|payment|amount))\b[^.?!]{0,55}\b(?:may|might|should|will|can)\s+(?:revert|reverse|disappear|clear|post|arrive|appear|be refunded|be reversed)\b", re.I)
_VAGUE_TIME = re.compile(r"\b(?:a|the|few|several|couple of)\s+(?:business |working )?(?:days?|weeks?|months?)\b", re.I)
_ORDER_NUMBER = re.compile(r"\b(?:share|send|provide|give|tell|confirm|include)\b[^.?!]{0,30}\b(?:order|account|tracking) (?:number|id)\b", re.I)
# Concrete places, controls and channels that must come from policy or the customer.
_SPECIFICS = re.compile(r"\b(?:post office|courier|carrier|warehouse|landlord|live chat|help cent(?:re|er)|mobile app|contact form|phone line|customer service line|click|tap|press|button|settings|voucher|discount|replacement unit|serial number|photos?|receipt)\b", re.I)
_BOILERPLATE = re.compile(r"\b(?:valued customer|your satisfaction is|we apologi[sz]e for any inconvenience|rest assured|as an ai|dear customer|hope this (?:message|email) finds you)\b", re.I)
_APOLOGY = re.compile(r"\b(?:sorry|apologi[sz]e|apologies|regret)\b", re.I)
_INTERNAL = re.compile(r"\b(?:policy (?:id|statement)|[A-Z]{3}-\d{2}(?:\.[a-z])?|json|retriev\w+|confidence score|classif\w+|prompt|language model)\b")
STEP_WORDING = {
    "account_recovery": re.compile(r"\b(?:try|use|start|go through|follow|complete|initiate|begin)\b[^.?!]{0,30}\b(?:account recovery|recovery (?:option|process|flow)|password reset)\b|\breset your password\b", re.I),
    "check_tracking": re.compile(r"\b(?:check|open|review|look at|visit)\b[^.?!]{0,30}\b(?:tracking|order details)\b", re.I),
    "check_delivery_location": re.compile(r"\b(?:check|ask|look)\b[^.?!]{0,40}\b(?:neighbou?rs?|delivery location|around|porch|door|accepted it)\b", re.I),
    "restart_device": re.compile(r"\b(?:restart|reboot|power[- ]cycle|unplug)(?: (?:it|the|your|again)\b)", re.I),
    "check_statement": re.compile(r"\bcheck\b[^.?!]{0,30}\bstatement\b", re.I),
    "check_spam": re.compile(r"\bcheck\b[^.?!]{0,30}\b(?:spam|junk)\b", re.I),
    "check_return_options": re.compile(r"\breview\b[^.?!]{0,20}\breturn options\b|\bstart (?:a|your|the) return\b", re.I),
}
INTENT_WORDS = {
    "account_or_access": r"sign|log ?in|account|access", "order_status": r"order|status|track", "delivery_late": r"deliver|late|delay|track|arriv",
    "delivery_promise": r"deliver|date|promis|arriv|track", "delivered_not_received": r"deliver|parcel|package", "missing_or_wrong_item": r"item|order|product|missing|wrong",
    "damaged_item_or_package": r"damag|broken|crack|packag", "return_or_refund": r"return|refund", "payment_or_charge": r"charg|bill|payment|transaction",
    "prime_membership": r"member|plan|benefit", "product_or_device_help": r"device|product|power|restart|turn", "customer_service_followup": r"contact|earlier|previous|update|conversation|request|again",
}


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def _first_unnegated(pattern: re.Pattern[str], text: str) -> str | None:
    for match in pattern.finditer(text):
        if not _NEGATION.search(text[:match.start()]):
            return match.group(0)
    return None


def validate_reply(reply: str, u: Understanding, policies: list[Policy], decision: str | None = None) -> list[Check]:
    reply = reply.replace("’", "'")
    supported = " ".join([u.message, *(fact.quote for fact in (*u.attempted.values(), *u.details.values())), *(policy.text for policy in policies)]).lower()
    checks: list[Check] = []

    def add(name: str, problem: str | None, ok: str) -> None:
        checks.append(Check(name, problem is None, ok if problem is None else problem))

    blocked = unsafe_reason(reply)
    live = _LIVE_STATE.search(reply) or _NOT_DONE.search(reply)
    action = _first_unnegated(_ACTION, reply)
    payment_outcome = _first_unnegated(_UNVERIFIED_PAYMENT_OUTCOME, reply)
    add("unsupported_claims", f"Blocked wording: {blocked.replace('_', ' ')}" if blocked else f"States live order or account status: “{live.group(0)}”" if live else f"Claims or promises an action: “{action}”" if action else f"Speculates about a payment outcome: {payment_outcome}" if payment_outcome else None,
        "No claimed action, outcome or live account status found")
    promise = _first_unnegated(_PROMISE, reply) or _first_unnegated(_TEAM_PROMISE, reply) or _first_unnegated(_OFFER, reply)
    add("promises", f"Promises or offers something nobody has agreed to: “{promise.strip()}”. Say a specialist needs to review it instead" if promise else None,
        "No promised follow-up, outcome or extra service")
    specific = next((match.group(0) for match in _SPECIFICS.finditer(reply) if match.group(0).lower() not in supported), None)
    if specific is None and (number := _first_unnegated(_ORDER_NUMBER, reply)):
        specific = number
    add("approved_instructions", f"Mentions something not in approved policy: “{specific}”" if specific else None, "No places, channels or requests missing from approved policy")
    secret = _first_unnegated(_SECRET_REQUEST, reply)
    add("credential_safety", f"Asks for sensitive data: “{secret}”" if secret else None, "Does not ask for passwords, codes or payment details")
    link = _LINK.search(reply)
    add("links_and_contacts", f"Contains a link or contact detail with no approved source: “{link.group(0)}”" if link else None, "No unapproved links or contact details")
    invented = [match.group(0) for pattern in (_TIME_OR_MONEY, _VAGUE_TIME) for match in pattern.finditer(reply) if match.group(0).lower() not in supported]
    add("times_and_amounts", f"Time or amount not found in the conversation or policy: “{invented[0]}”" if invented else None, "No invented dates, timeframes or amounts")
    repeated = [key for key in u.attempted if key in STEP_WORDING and _first_unnegated(STEP_WORDING[key], reply)]
    # "after trying account recovery" acknowledges a step; only an instruction repeats it.
    add("repeated_advice", f"Repeats a step the customer already took: {repeated[0].replace('_', ' ')}" if repeated else None, "Does not repeat steps the customer already took")
    tone = "Uses stock phrasing" if _BOILERPLATE.search(reply) else "Apologises more than twice" if len(_APOLOGY.findall(reply)) > 2 else "Mentions internal details" if _INTERNAL.search(reply) else None
    add("tone", tone, "No stock phrases, over-apology or internal details")
    questions = reply.count("?") + reply.count("？")
    add("focus", f"Asks {questions} questions; the limit is 2" if questions > 2 else "Reply is too long for one support message" if len(reply.split()) > 130 else None, "At most two questions and a readable length")
    if u.language == "en" and u.primary_intent in INTENT_WORDS and not u.says_resolved:
        relevant = re.search(INTENT_WORDS[u.primary_intent], reply, re.I)
        add("relevance", None if relevant else "Does not mention the customer's issue", "Mentions the customer's issue")
    if decision == "HUMAN_REVIEW" and u.language == "en" and u.turn > 1 and not u.says_resolved:
        add("handover", None if _HANDOVER.search(reply) else "Does not say that a specialist needs to review this", "Says that a person needs to review this")
    if u.language not in {"en", "und"}:
        add("language", None if looks_like(reply, u.language) else "Reply is not in the customer's language", "Reply matches the customer's language")
    return checks
