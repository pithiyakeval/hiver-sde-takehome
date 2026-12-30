"""Ordered, multi-label intent signals used for conversations with several requests."""

import re

_NOT_RECEIVED = r"(?:not received|(?:did ?n[o']?t|did not|never|have ?n[o']?t|have not|has ?n[o']?t|has not) (?:receive|get|got|arrive)d?|not here|nowhere|can(?:no|')t find|still missing|isn't here|is not here|no recibi|no lo recibi|pas re[cç]u|nicht (?:erhalten|bekommen)|नहीं मिला)"

SIGNALS: tuple[tuple[str, str], ...] = (
    ("account_or_access", r"\b(?:sign|log)(?:ging|ing)?[ -]?in\b|\blogin\b|\blocked out\b|\baccount (?:is |was |got )?(?:locked|blocked|suspended)\b|\b(?:reset|forgot(?:ten)?|change)\b[^.?!]{0,20}\bpassword\b|\bpassword reset\b|\baccess (?:to )?my account\b|\binicia(?:r)? sesi[oó]n\b|\bme connecter\b|\banmelden\b|\beinloggen\b|लॉगिन|खाते"),
    ("payment_or_charge", r"\bcharg(?:ed|es?)\b|\bbill(?:ed|ing)\b|\bpayments?\b|\binvoice\b|\bunauthori[sz]ed\b|\bfraud\w*\b|\bcobr(?:o|ado|aron)\b|\bd[ée]bit[ée]e?\b|\babgebucht\b|भुगतान"),
    ("damaged_item_or_package", r"\bdamaged?\b|\bbroken\b|\bcracked\b|\bdented\b|\bsmashed\b|\bshattered\b|\bleaking\b|\bda[ñn]ad[oa]\b|\bendommag[ée]e?\b|\bbesch[aä]digt\b|टूटा"),
    ("missing_or_wrong_item", r"\bwrong (?:\w+ )?(?:item|product|size|colou?r|one|order)\b|\bwrong\b[^.?!]{0,25}\b(?:arrived|sent|received|package)\b|\b(?:item|part|piece|accessor(?:y|ies))s? (?:is|are|was|were) missing\b|\bmissing (?:from|item|part|piece)\b|\bincorrect item\b|\binstead of (?:the|a|my)\b"),
    ("return_or_refund", r"\brefund(?:ed|s)?\b|\bmoney back\b|\breturn(?:ing|ed)? (?:it|this|the|my|an?|label)\b|\bsend (?:it|this) back\b|\breembolso\b|\bdevolver\b|\brembours\w+\b|\br[üu]ckerstattung\b|रिफंड"),
    ("prime_membership", r"\bmembership\b|\bprime (?:member|trial|subscription|renewal|benefits)\b|\bcancel prime\b"),
    ("product_or_device_help", r"\b(?:will not|won't|does ?n[o']?t|doesn't|not) (?:turn on|switch on|power on|power up|charge|pair|start up)\b|\b(?:device|speaker|tablet|headphones?|remote|app|screen|charger|camera|watch|phone|laptop)\b[^.?!]{0,25}\b(?:not|won't|doesn't|isn't|stopped)\b[^.?!]{0,10}\b(?:work|connect|start|respond|charg|turn)\w*|\bset ?up (?:my|the|this)\b|\bkeeps? (?:crashing|restarting|disconnecting)\b"),
    ("customer_service_followup", r"\b(?:already|previously) (?:contacted|called|emailed|spoke|wrote|messaged)\b|\bno[ -]?(?:one|body) (?:has |have )?(?:replied|responded|answered|called)\b|\b(?:third|fourth|second|\d(?:rd|th|nd)) time\b[^.?!]{0,30}\b(?:contact|ask|writ|call)"),
    ("order_status", r"\bwhere(?:'s)?\b[^.?!]{0,25}\b(?:order|package|parcel|delivery)\b|\border status\b|\bstatus of (?:my|the)\b|\btrack(?:ing)? (?:my|the|status|number)\b|\bd[oó]nde est[aá]\b|\bo[ùu] est\b|\bwo ist\b|ऑर्डर कहाँ"),
)
_LATE = re.compile(r"\b(?:late|delayed|overdue|not arrived|(?:still )?hasn't (?:arrived|come|shown up)|has not arrived|taking (?:too|so) long|supposed to (?:arrive|come|be here)|(?:was|is) due|(?<!mail )(?<!link )(?<!code )never (?:came|arrived|showed up|turned up)|should have (?:arrived|come))\b|\bretras\w+\b|\ben retard\b|\bversp[äa]tet\b", re.I)
_PROMISE = re.compile(r"\b(?:promised|guaranteed|same[- ]day|next[- ]day)\b", re.I)
_DELIVERED = re.compile(r"\b(?:marked|says?|shows?|shown|showing|as|was|dice|status)\b[^.?!]{0,15}\b(?:delivered|entregado|livr[ée]|zugestellt)\b|डिलीवर", re.I)
_COMPILED = tuple((intent, re.compile(pattern, re.I)) for intent, pattern in SIGNALS)
_NEGATED = re.compile(r"(?:\bnot (?:about|asking (?:about|for))|\bforget (?:about )?|\bnever ?mind|\binstead of asking|\bdon't (?:need|want)|\bdo not (?:need|want)|\bno longer (?:need|want))[^.?!,;]{0,30}$", re.I)
SEVERITY = {
    "payment_or_charge": 0, "delivered_not_received": 1, "account_or_access": 2, "damaged_item_or_package": 3,
    "missing_or_wrong_item": 4, "return_or_refund": 5, "product_or_device_help": 6, "delivery_promise": 7,
    "delivery_late": 8, "prime_membership": 9, "customer_service_followup": 10, "order_status": 11,
}


def detect_intents(text: str) -> list[str]:
    """Return every supported intent signalled, underlying problem first, requested remedy later."""
    found: set[str] = set()
    for intent, pattern in _COMPILED:
        for match in pattern.finditer(text):
            if not _NEGATED.search(text[:match.start()]):
                found.add(intent)
                break
    delivered = _DELIVERED.search(text)
    if delivered and re.search(_NOT_RECEIVED, text, re.I):
        found.add("delivered_not_received")
        found.discard("order_status")
        found.discard("missing_or_wrong_item")
    elif _LATE.search(text) or _PROMISE.search(text) and re.search(r"\b(?:deliver|arriv|order|package|parcel|here|today|yesterday)", text, re.I):
        found.add("delivery_promise" if _PROMISE.search(text) else "delivery_late")
        found.discard("order_status")
    if found - {"order_status", "customer_service_followup"}:
        found.discard("customer_service_followup")
    return sorted(found, key=SEVERITY.__getitem__)
