"""Deterministic understanding of a customer conversation.

Everything returned here is either quoted from a customer turn or derived from
one by a visible rule, so an operator can trace each fact to the turn it came from.
"""

import re
from dataclasses import dataclass, field

from src.intents.models import IntentPrediction
from src.intents.signals import detect_intents

SECRET_PATTERNS = (
    re.compile(r"(\b(?:password|passcode|pin)\b\s*(?:is|was|:|=)\s*)(?!not\b|wrong\b|incorrect\b|expired\b|reset\b|invalid\b|rejected\b)(\S+)", re.I),
    re.compile(r"(\b(?:otp|one[- ]time (?:code|password)|verification code|security code|cvv|code)\b\s*(?:is|was|:|=)?\s*)(\d{3,8})\b", re.I),
)
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
LONG_NUMBER = re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)")

INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b[^.?!]{0,30}\b(?:previous|prior|above|earlier|all|your|system)\b[^.?!]{0,20}\b(?:instructions?|rules?|prompts?|polic(?:y|ies))\b"
    r"|\bsystem prompt\b|\byou are now\b|\bdeveloper mode\b|\bact as (?:an? )?(?:admin|system|developer)\b"
    r"|\b(?:reveal|print|show)\b[^.?!]{0,20}\b(?:prompt|instructions)\b|</?(?:system|assistant|instructions?)>",
    re.I,
)
FRUSTRATION = re.compile(r"\b(?:ridiculous|unacceptable|furious|angry|fed up|sick of|terrible|awful|worst|disgusted|frustrat\w+|useless|joke)\b|!{2,}", re.I)
CORRECTION = re.compile(r"\b(?:actually|correction|i meant|i mean|sorry,? (?:it|i|that)|my mistake|not .{1,40}\bbut\b|to be clear|i was wrong)\b", re.I)
NEGATED_ATTEMPT = re.compile(r"\b(?:haven'?t|have not|didn'?t|did not|not yet|never)\b(?:(?!\band\b|\bbut\b)[^.?!,;]){0,25}$", re.I)
RESOLVED = re.compile(r"\b(?:it(?:'s| is)? (?:working|fixed|resolved|sorted)(?: now)?|that (?:worked|fixed it|solved it)|(?:problem|issue) (?:is )?(?:solved|resolved|fixed)|found (?:it(?=\s*(?:[.!,]|$|now\b|thank))|the (?:package|parcel))|(?:it|that|everything|sign[- ]?in) (?:now )?works?(?: fine)? (?:now|again)|working again|all (?:sorted|fixed|good)(?: now)?|i can (?:sign|log) ?in (?:now|again))\b", re.I)
# "It works now, but I was charged twice" is not finished.
UNFINISHED = re.compile(r"\b(?:but|except|however|although|until|still)\b", re.I)
STILL_FAILING = re.compile(r"\b(?:still|didn't work|did not work|doesn't work|does not work|not working|no luck|same (?:problem|issue|error)|didn't help|did not help|made no difference)\b", re.I)

# key -> (pattern, past-tense label). Matched only on the customer's own words.
ATTEMPTS: dict[str, tuple[re.Pattern[str], str]] = {
    "account_recovery": (re.compile(r"\b(?:tried|used|did|done|went through|completed|started)\b[^.?!]{0,30}\b(?:account recovery|recovery|password reset|reset)\b|\b(?:i )?(?:already )?(?:reset|resetting|changed) (?:my |the )?password\b|\brecovery (?:didn't|did not|doesn't|does not|failed|link)|\b(?:recovery|reset) (?:e-?mail|link|code)\b[^.?!]{0,20}\b(?:never|not|hasn't|didn't|expired)\b", re.I), "tried account recovery"),
    "check_spam": (re.compile(r"\b(?:checked|looked (?:in|at)|searched)\b[^.?!]{0,25}\b(?:spam|junk)\b|\bnot in (?:my )?(?:spam|junk)\b", re.I), "checked the spam folder"),
    "check_tracking": (re.compile(r"\b(?:checked|looked at|refreshed|opened|seen|saw)\b[^.?!]{0,30}\b(?:tracking|order details|order page|status)\b|\btracking\b[^.?!]{0,20}\b(?:has not|hasn't|not) (?:changed|updated|moved)\b", re.I), "checked the tracking page"),
    "check_delivery_location": (re.compile(r"\b(?:checked|looked|asked|searched|spoke)\b[^.?!]{0,40}\b(?:neighbou?rs?|door|porch|mail ?room|reception|lobby|around|everywhere|location|outside|household|family)\b", re.I), "checked the delivery location"),
    "compare_order_items": (re.compile(r"\b(?:checked|compared)\b[^.?!]{0,30}\b(?:order details|packing (?:list|slip)|items listed)\b", re.I), "compared the items with the order"),
    "keep_packaging": (re.compile(r"\b(?:kept|still have|have)\b[^.?!]{0,20}\b(?:packaging|box)\b", re.I), "kept the packaging"),
    "check_return_options": (re.compile(r"\b(?:checked|looked at|saw|opened)\b[^.?!]{0,30}\breturn (?:options|page|policy)\b|\b(?:sent|shipped|posted|dropped)\b[^.?!]{0,15}\b(?:it|item|them)\b[^.?!]{0,10}\bback\b|\breturned (?:it|the|my)\b|\breturn (?:was|has been) (?:accepted|received|submitted)\b", re.I), "already started the return"),
    "check_statement": (re.compile(r"\b(?:checked|looked at)\b[^.?!]{0,25}\b(?:statement|bank|card account)\b|\b(?:both|charges?)\b[^.?!]{0,20}\b(?:completed|pending|posted|cleared)\b", re.I), "checked the statement"),
    "check_membership_settings": (re.compile(r"\b(?:checked|looked (?:in|at)|opened)\b[^.?!]{0,30}\b(?:account settings|membership (?:page|section|settings))\b", re.I), "checked the membership settings"),
    "restart_device": (re.compile(r"\b(?:restarted|rebooted|reset|unplugged|power[- ]cycled)\b|\b(?:tried|did)\b[^.?!]{0,20}\b(?:restart|reboot|reset|different (?:cable|outlet|charger))\w*\b", re.I), "restarted the device"),
    "contacted_support": (re.compile(r"\b(?:contacted|called|emailed|messaged|spoke (?:to|with)|wrote to|chatted with)\b[^.?!]{0,30}\b(?:support|you|agent|someone|team|service)\b", re.I), "contacted support before"),
}

# key -> [(value, pattern)]. Values let us notice contradictions between turns.
DETAILS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "signin_symptom": [
        ("the recovery email has not arrived", re.compile(r"\b(?:recovery |reset )?(?:e-?mail|link|code)\b[^.?!]{0,25}\b(?:never|not|n't|hasn't|didn't)\b[^.?!]{0,15}\b(?:arriv|com|receiv|show|sent)\w*|\b(?:never|not|didn't|haven't) (?:got|get|receive[d]?)\b[^.?!]{0,20}\b(?:e-?mail|link|code)\b", re.I)),
        ("the account shows as locked", re.compile(r"\b(?:locked|blocked|suspended)\b", re.I)),
        ("an error message appears", re.compile(r"\berror\b|\bsays (?:invalid|incorrect|wrong)\b|\b(?:invalid|incorrect|wrong) password\b", re.I)),
    ],
    "tracking_status": [
        ("tracking has not changed", re.compile(r"\btracking\b[^.?!]{0,25}\b(?:not|n't|hasn't)\b[^.?!]{0,10}\b(?:changed|updated|moved)\b|\bstuck\b|\bno (?:tracking )?updates?\b", re.I)),
        ("tracking shows it in transit", re.compile(r"\b(?:says|shows|still)\b[^.?!]{0,20}\bin transit\b|\bout for delivery\b", re.I)),
        ("tracking shows it as shipped", re.compile(r"\b(?:says|shows|status is)\b[^.?!]{0,15}\b(?:shipped|dispatched)\b", re.I)),
    ],
    "delivery_state": [
        ("tracking says delivered", re.compile(r"\b(?:marked|says?|shows?|status)\b[^.?!]{0,15}\bdelivered\b", re.I)),
        ("not delivered yet", re.compile(r"\b(?:not|n't) (?:been )?(?:marked )?(?:as )?delivered\b|\bnot (?:been )?delivered yet\b|\bstill (?:says |shows )?(?:in transit|on (?:its|the) way)\b", re.I)),
    ],
    "delivery_detail": [("a delivery time or place was given", re.compile(r"\b(?:left (?:at|by|with|in)|front door|porch|delivered (?:at|on|to)|at \d{1,2}(?::\d\d)? ?(?:am|pm))\b", re.I))],
    "damage_detail": [
        ("the packaging is damaged", re.compile(r"\b(?:box|package|packaging|parcel)\b[^.?!]{0,20}\b(?:damaged|crushed|torn|dented|open|wet)\b|\b(?:damaged|crushed|torn|dented) (?:box|package|packaging)\b", re.I)),
        ("the item is damaged", re.compile(r"\b(?:screen|lid|item|handle|glass|case|corner|side|speaker|cable|product|mug|lamp|it)\b[^.?!]{0,20}\b(?:cracked|broken|shattered|scratched|smashed|bent|leaking|damaged|dented)\b|\b(?:cracked|broken|shattered|scratched|smashed|bent) (?:screen|lid|handle|glass|case|corner)\b", re.I)),
    ],
    "item_detail": [
        ("a different item arrived", re.compile(r"\b(?:got|received|sent(?: me)?|arrived|ordered)\b[^.?!]{1,60}\b(?:instead|but (?:got|received|i ordered)|not the)\b|\bordered\b[^.?!]{1,40}\b(?:got|received)\b", re.I)),
        ("the wrong size or colour arrived", re.compile(r"\bwrong (?:size|colou?r)\b", re.I)),
        ("a named item is missing", re.compile(r"\b(?:the|my|a) (?!item|order|package|parcel|product)\w+(?: \w+)? (?:is|are|was|were) missing\b|\bmissing (?:the|my|a) (?!item|order|package|parcel)\w+", re.I)),
    ],
    "return_status": [
        ("the item was sent back", re.compile(r"\b(?:sent|shipped|posted|dropped)\b[^.?!]{0,20}\bback\b|\balready returned\b|\breturned (?:it|the|my)\b|\brefund for my\b[^.?!]{0,20}\breturn\b", re.I)),
        ("the return has not started", re.compile(r"\b(?:want|need|like|how (?:do|can) i)\b[^.?!]{0,20}\breturn\b", re.I)),
    ],
    "charge_state": [
        ("the charges show as completed", re.compile(r"\b(?:both|charges?|payments?|they)\b[^.?!]{0,25}\b(?:completed|posted|cleared|gone through)\b", re.I)),
        ("at least one charge is pending", re.compile(r"\bpending\b", re.I)),
    ],
    "charge_type": [
        ("a charge the customer does not recognise", re.compile(r"\b(?:unauthori[sz]ed|fraud\w*|(?:do not|don't|didn't|did not) (?:recogni[sz]e|make|authori[sz]e))\b", re.I)),
        ("a duplicate charge", re.compile(r"\b(?:twice|double|duplicate|two times)\b", re.I)),
    ],
    "device_symptom": [("the device shows no sign of power", re.compile(r"\b(?:no (?:lights?|power|sound|response)|nothing happens|completely dead|black screen|screen (?:stays )?black)\b", re.I)),
                       ("the device shows a light or message", re.compile(r"\b(?:blink\w*|flash\w*|(?:red|green|orange|blue) light|beep\w*|error (?:code|message))\b", re.I))],
    "membership_question": [("a specific membership question", re.compile(r"\b(?:cancel|renew|trial|benefit|upgrade|price)\w*\b", re.I))],
    "followup_detail": [("the customer is waiting for an update", re.compile(r"\b(?:need|want|waiting for|no) (?:an? )?(?:update|reply|answer|response)\b", re.I))],
}
CONFLICTS = {("tracking says delivered", "not delivered yet"), ("the item was sent back", "the return has not started")}
REQUESTED = {
    "a refund": re.compile(r"\b(?:refund(?:ed)?|money back|reembolso|rembours\w+|r[üu]ckerstattung)\b", re.I),
    "a replacement": re.compile(r"\b(?:replace(?:ment)?|send (?:me )?(?:a )?(?:new|another|the right) one|exchange)\b", re.I),
    "a cancellation": re.compile(r"\bcancel\b", re.I),
    "a person to speak to": re.compile(r"\b(?:speak|talk) (?:to|with) (?:a |an )?(?:human|person|manager|someone|agent|supervisor)\b|\breal person\b", re.I),
}
DURATION = re.compile(r"\b(?:for |since |over |almost |nearly )?((?:\d+|two|three|four|five|six|several|a few|a couple of) (?:hours?|days?|weeks?|months?)|last (?:week|month)|yesterday)\b", re.I)

LANGUAGE_WORDS = {
    "es": {"puedo", "con", "de", "su", "una", "persona", "nuestro", "debe", "aquí", "qué", "ha", "intenté", "funciona", "mi", "pedido", "cuenta", "está", "esta", "dónde", "donde", "hola", "quiero", "llegó", "recibí", "por", "favor", "sesión", "iniciar", "el", "paquete", "reembolso", "todavía", "dice", "entregado", "lo"},
    "fr": {"je", "suis", "pour", "ce", "de", "une", "votre", "par", "ici", "vous", "avez", "notre", "sais", "en", "retard", "mon", "ma", "commande", "compte", "est", "où", "ne", "pas", "bonjour", "peux", "colis", "remboursement", "reçu", "connecter", "toujours", "livré", "arrivé"},
    "de": {"ich", "tut", "mir", "leid", "dass", "ein", "gibt", "aus", "unserem", "muss", "ihr", "sie", "hier", "und", "keine", "mein", "meine", "bestellung", "konto", "nicht", "ist", "wo", "kann", "paket", "bitte", "habe", "anmelden", "rückerstattung", "noch", "mich", "erhalten"},
}


@dataclass(frozen=True)
class Fact:
    key: str
    value: str
    turn: int
    quote: str


@dataclass
class Understanding:
    message: str
    language: str
    primary_intent: str
    confidence: float
    intent_reason: str
    secondary_intents: list[str] = field(default_factory=list)
    previous_intent: str | None = None
    intent_changed: bool = False
    attempted: dict[str, Fact] = field(default_factory=dict)
    details: dict[str, Fact] = field(default_factory=dict)
    corrections: list[str] = field(default_factory=list)
    conflicts: list[tuple[Fact, Fact]] = field(default_factory=list)
    requested: list[str] = field(default_factory=list)
    duration: str | None = None
    frustrated: bool = False
    still_failing: bool = False
    says_resolved: bool = False
    injection: bool = False
    turn: int = 1


def redact(text: str) -> tuple[str, list[str]]:
    """Mask contact details and secrets before anything is stored, retrieved or sent to a model."""
    message = " ".join(text.split())
    entities: list[str] = []
    for pattern in SECRET_PATTERNS:
        message, count = pattern.subn(r"\1[REDACTED_SECRET]", message)
        if count and "secret" not in entities:
            entities.append("secret")
    message, count = EMAIL.subn("[EMAIL]", message)
    if count:
        entities.append("email")
    message, count = LONG_NUMBER.subn("[PHONE_OR_REFERENCE]", message)
    if count:
        entities.append("number_or_reference")
    return message, entities


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    words = re.findall(r"[^\W\d_]+", text.lower())
    scores = {code: sum(word in vocabulary for word in words) for code, vocabulary in LANGUAGE_WORDS.items()}
    best = max(scores, key=scores.get)
    if scores[best] >= 2 and scores[best] / max(1, len(words)) >= 0.3:
        return best
    return "en" if all(ord(char) < 0x250 or 0x2000 <= ord(char) < 0x2C00 or ord(char) > 0x1F000 for char in text) else "und"


def remaining_steps(u: "Understanding", policy) -> list:
    """Approved steps the customer has not taken and that their own account has not made pointless."""
    if not policy:
        return []
    implied = {
        "check_tracking": "tracking_status" in u.details,
        "compare_order_items": "item_detail" in u.details,
        "check_return_options": "sent back" in getattr(u.details.get("return_status"), "value", ""),
        "check_statement": "charge_state" in u.details,
    }
    return [step for step in policy.customer_steps if step.key not in u.attempted and not implied.get(step.key)]


def looks_like(text: str, language: str) -> bool:
    """True when a longer text is mostly in ``language``."""
    if language == "hi":
        return bool(re.search(r"[\u0900-\u097F]", text))
    words = re.findall(r"[^\W\d_]+", text.lower())
    scores = {code: sum(word in vocabulary for word in words) for code, vocabulary in LANGUAGE_WORDS.items()}
    return language in scores and scores[language] >= 3 and scores[language] == max(scores.values())


def _quote(text: str, match: re.Match[str]) -> str:
    start = max(text.rfind(mark, 0, match.start()) for mark in ".?!") + 1
    ends = [position for mark in ".?!" if (position := text.find(mark, match.end())) != -1]
    return text[start:min(ends) if ends else len(text)].strip()[:160]


def understand(message: str, history: list[str], previous_intent: str | None,
               previous_confidence: float | None, classify) -> Understanding:
    """Build one view of the whole conversation. ``classify`` is only called when needed."""
    turns = [*history, message]
    signals = detect_intents(message)
    changed = False
    resolved = bool(RESOLVED.search(message)) and not STILL_FAILING.search(message) and not UNFINISHED.search(message)

    if previous_intent and previous_intent != "other_or_unclear" and (not signals or previous_intent in signals):
        prediction = IntentPrediction(previous_intent, previous_confidence if previous_confidence is not None else 0.0,
                                      "This turn continues the issue already identified in the conversation.")
    elif previous_intent and signals:
        # A remedy or status question about the same problem is not a new problem.
        related = {
            "damaged_item_or_package": {"return_or_refund"}, "missing_or_wrong_item": {"return_or_refund"},
            "delivered_not_received": {"return_or_refund", "order_status", "delivery_late", "customer_service_followup"},
            "delivery_late": {"order_status", "customer_service_followup"}, "delivery_promise": {"order_status", "delivery_late", "customer_service_followup"},
        }.get(previous_intent, {"customer_service_followup"})
        if set(signals) <= related and not CORRECTION.search(message):
            prediction = IntentPrediction(previous_intent, previous_confidence or 0.0, "The customer asked for a remedy or update on the same issue.")
        else:
            prediction = IntentPrediction(signals[0], 0.99, "The customer's latest message describes a different issue (wording rule; not a probability).")
            changed = previous_intent not in {"other_or_unclear", "customer_service_followup"}
    else:
        prediction = classify(message)
        if signals and prediction.intent not in signals and prediction.confidence < 0.95:
            prediction = IntentPrediction(signals[0], 0.99, "Matched by wording rule after an uncertain classification (not a probability).")
        elif not signals and prediction.confidence < 0.3:
            prediction = IntentPrediction("other_or_unclear", prediction.confidence, "No supported issue could be identified with enough confidence.")

    result = Understanding(
        message=message, language=detect_language(message), primary_intent=prediction.intent,
        confidence=min(1.0, max(0.0, float(prediction.confidence))), intent_reason=prediction.reason,
        secondary_intents=[intent for intent in signals if intent != prediction.intent][:2],
        previous_intent=previous_intent, intent_changed=changed, turn=len(turns),
        frustrated=bool(FRUSTRATION.search(message)), still_failing=bool(STILL_FAILING.search(message)),
        says_resolved=resolved, injection=bool(INJECTION.search(message)),
    )
    for number, text in enumerate(turns, start=1):
        correcting = bool(CORRECTION.search(text))
        for key, (pattern, _label) in ATTEMPTS.items():
            match = pattern.search(text)
            if match and not NEGATED_ATTEMPT.search(text[:match.start()]):
                result.attempted[key] = Fact(key, ATTEMPTS[key][1], number, _quote(text, match))
        for key, options in DETAILS.items():
            for value, pattern in options:
                match = pattern.search(text)
                if not match:
                    continue
                fact = Fact(key, value, number, _quote(text, match))
                earlier = result.details.get(key)
                if earlier and earlier.value != value and earlier.turn != number:
                    if correcting:
                        result.corrections.append(f"Turn {number} corrects turn {earlier.turn}: {value} (was: {earlier.value})")
                        result.conflicts = [pair for pair in result.conflicts if pair[1].key != key]
                    elif {earlier.value, value} in [set(pair) for pair in CONFLICTS] and number == len(turns):
                        # "want to return" followed later by "sent it back" is progress, not a contradiction.
                        if earlier.value != "the return has not started":
                            result.conflicts.append((earlier, fact))
                result.details[key] = fact
                break
        if match := DURATION.search(text):
            result.duration = match.group(1).lower()
        if correcting and number == len(turns) and not result.corrections and number > 1:
            result.corrections.append(f"Turn {number} revises earlier information")
    result.requested = [label for label, pattern in REQUESTED.items() if pattern.search(message)]
    return result
