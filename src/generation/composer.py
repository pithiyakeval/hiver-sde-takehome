"""Compose a specific customer reply from conversation facts and approved policy, without an LLM."""

from dataclasses import dataclass, field

from src.knowledge.policies import Policy, PolicyLibrary
from src.pipeline.conversation import Understanding, remaining_steps

TOPIC = {
    "account_or_access": "signing in", "order_status": "your order status", "delivery_late": "your late delivery",
    "delivery_promise": "the missed delivery date", "delivered_not_received": "the missing parcel",
    "missing_or_wrong_item": "the wrong or missing item", "damaged_item_or_package": "the damage",
    "return_or_refund": "your return or refund", "payment_or_charge": "the charge", "prime_membership": "your membership",
    "product_or_device_help": "the device", "customer_service_followup": "your earlier request", "other_or_unclear": "your request",
}
HANDOFF = {
    "account_or_access": "a specialist will need to review your access with you after a secure identity check",
    "delivered_not_received": "a specialist needs to investigate the delivery",
    "payment_or_charge": "a billing specialist needs to review the charge",
    "return_or_refund": "a specialist needs to confirm where your return or refund stands",
    "missing_or_wrong_item": "a specialist needs to compare what you ordered with what arrived",
    "damaged_item_or_package": "a specialist needs to review the damage",
    "product_or_device_help": "a specialist needs to look into the device issue",
    "customer_service_followup": "a specialist needs to review your earlier conversation",
}
SECURITY = {
    "account_or_access": "For your security, please don't send passwords or one-time codes here.",
    "payment_or_charge": "Please don't send full card or bank details here.",
}
LOCALIZED = {
    "es": {"thanks": "Gracias por la información adicional.", "ack": "Lamento el problema con {topic}.", "handoff": "Una persona de nuestro equipo debe revisar su caso.", "security": "Por seguridad, no envíe contraseñas, códigos ni datos de tarjeta aquí.", "question": "¿Qué ha intentado hasta ahora y qué ocurrió?", "default": "su solicitud",
           "topics": {"account_or_access": "el acceso a su cuenta", "order_status": "su pedido", "delivery_late": "el retraso de su entrega", "delivered_not_received": "el paquete que no ha recibido", "return_or_refund": "su devolución o reembolso", "payment_or_charge": "el cobro", "damaged_item_or_package": "el artículo dañado"}},
    "fr": {"thanks": "Merci pour ces précisions.", "ack": "Je suis désolé pour ce problème concernant {topic}.", "handoff": "Un membre de notre équipe doit examiner votre demande.", "security": "Par sécurité, n'envoyez pas de mot de passe, de code ni de données bancaires ici.", "question": "Qu'avez-vous déjà essayé, et que s'est-il passé ?", "default": "votre demande",
           "topics": {"account_or_access": "l'accès à votre compte", "order_status": "votre commande", "delivery_late": "le retard de livraison", "delivered_not_received": "le colis non reçu", "return_or_refund": "votre retour ou remboursement", "payment_or_charge": "le débit", "damaged_item_or_package": "l'article endommagé"}},
    "de": {"thanks": "Danke für die zusätzlichen Informationen.", "ack": "Es tut mir leid, dass es ein Problem gibt: {topic}.", "handoff": "Jemand aus unserem Team muss Ihr Anliegen prüfen.", "security": "Bitte senden Sie hier aus Sicherheitsgründen keine Passwörter, Codes oder Kartendaten.", "question": "Was haben Sie bereits versucht, und was ist dabei passiert?", "default": "Ihr Anliegen",
           "topics": {"account_or_access": "Zugang zu Ihrem Konto", "order_status": "Ihre Bestellung", "delivery_late": "verspätete Lieferung", "delivered_not_received": "nicht erhaltenes Paket", "return_or_refund": "Rückgabe oder Rückerstattung", "payment_or_charge": "Abbuchung", "damaged_item_or_package": "beschädigter Artikel"}},
    "hi": {"thanks": "अतिरिक्त जानकारी के लिए धन्यवाद।", "ack": "{topic} में हुई परेशानी के लिए हमें खेद है।", "handoff": "हमारी टीम के एक सदस्य को आपके मामले की समीक्षा करनी होगी।", "security": "सुरक्षा के लिए, कृपया यहाँ पासवर्ड, कोड या कार्ड की जानकारी न भेजें।", "question": "आपने अब तक क्या प्रयास किया है, और क्या हुआ?", "default": "आपके अनुरोध",
           "topics": {"account_or_access": "आपके खाते", "order_status": "आपके ऑर्डर", "delivery_late": "डिलीवरी", "delivered_not_received": "आपके पार्सल", "return_or_refund": "आपके रिफंड", "payment_or_charge": "भुगतान"}},
}


@dataclass
class Composition:
    reply: str
    citations: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    suggested_steps: list[str] = field(default_factory=list)


def _acknowledge(u: Understanding) -> str:
    tried, detail = u.attempted, u.details
    intent = u.primary_intent
    if intent == "account_or_access":
        symptom = detail.get("signin_symptom")
        if "account_recovery" in tried:
            return "I'm sorry you still can't sign in after trying account recovery." + (" Thanks for confirming that the recovery email hasn't arrived." if symptom and "email" in symptom.value else "")
        if symptom and "email" in symptom.value:
            return "I'm sorry you can't sign in and that the recovery email hasn't arrived."
        return "I'm sorry you can't sign in to your account" + (", and that it shows as locked." if symptom and "locked" in symptom.value else ".")
    if intent == "order_status":
        status = detail.get("tracking_status")
        if status:
            return f"Thanks for checking. I understand {status.value}, and I can't see live orders from here."
        if "check_tracking" in tried:
            return "Thanks for checking the tracking page."
        return "I can't see live orders from here, but I can point you to the latest update."
    if intent in {"delivery_late", "delivery_promise"}:
        lead = "I'm sorry your delivery missed the date you were given." if intent == "delivery_promise" else "I'm sorry your delivery is running late."
        if "tracking_status" in detail and "not changed" in detail["tracking_status"].value:
            return lead[:-1] + " and that the tracking hasn't changed."
        return lead
    if intent == "delivered_not_received":
        if "check_delivery_location" in tried:
            return "Thanks for checking the delivery location. I'm sorry the parcel still hasn't turned up."
        return "I'm sorry your parcel shows as delivered when you haven't received it."
    if intent == "damaged_item_or_package":
        known = detail.get("damage_detail")
        return "I'm sorry your order arrived damaged." + (" Thanks for explaining that " + known.value + "." if known else "")
    if intent == "missing_or_wrong_item":
        known = detail.get("item_detail")
        return "I'm sorry your order wasn't right." + (" Thanks for explaining that " + known.value + "." if known else "")
    if intent == "return_or_refund":
        sent = detail.get("return_status")
        if sent and "sent back" in sent.value:
            if u.turn > 1 and u.duration and sent.turn == u.turn:
                return f"Thanks for confirming you sent the item back ({u.duration} ago)." if "ago" in u.message.lower() else "Thanks for confirming you've sent the item back."
            return "I understand you've sent the item back and are waiting for your refund."
        return "I can help with the next step for your return or refund."
    if intent == "payment_or_charge":
        known = detail.get("charge_type")
        if known and "recognise" in known.value:
            return "I'm sorry you've found a charge you don't recognise. That needs prompt attention."
        state = detail.get("charge_state")
        if state:
            return f"Thanks for checking. It helps to know that {state.value}."
        if known:
            return "I'm sorry you're seeing what looks like a duplicate charge."
        return "I'm sorry there's a problem with a charge."
    if intent == "prime_membership":
        return "Thanks for your question about your membership."
    if intent == "product_or_device_help":
        if "restart_device" in tried:
            return "Thanks for trying a restart. I'm sorry the device still isn't working."
        return "I'm sorry the device isn't working as it should."
    if intent == "customer_service_followup":
        return "I'm sorry you've had to contact us again about this."
    return "Thanks for getting in touch. I want to make sure I understand what you need."


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def compose(u: Understanding, decision: str, policy: Policy | None, library: PolicyLibrary,
            missing: list, reason_code: str = "") -> Composition:
    """Return a reply whose every instruction maps to an approved policy statement."""
    out = Composition("")
    if u.language in LOCALIZED:
        text = LOCALIZED[u.language]
        topic = text["topics"].get(u.primary_intent, text["default"])
        parts = [text["ack"].format(topic=topic), text["handoff"], text["question"]]
        if u.turn > 1:
            parts = [text["thanks"], text["ack"].format(topic=topic), text["handoff"]]  # The question was asked in the first reply.
        if u.primary_intent in SECURITY:
            parts.insert(2, text["security"])
        out.questions = [text["question"]] if u.turn == 1 else []
        out.reply = _cap(" ".join(parts))
        return out

    if reason_code == "prompt_injection_suspected" and u.primary_intent == "other_or_unclear":
        out.reply = "Thanks for your message. I can help with orders, deliveries, returns, charges and account access. What do you need help with?"
        out.questions = ["What do you need help with?"]
        return out

    if u.says_resolved:
        out.reply = f"I'm glad that's sorted, and thanks for letting us know. If anything else comes up with {TOPIC[u.primary_intent]}, reply here and we'll pick it up from this conversation."
        return out

    parts: list[str] = []
    if u.frustrated or reason_code == "repeated_unresolved":
        parts.append("I understand this has gone on longer than it should.")
    if not u.conflicts:
        parts.append(_acknowledge(u))
    else:
        parts.append("Thanks for the update.")
        earlier, later = u.conflicts[-1]
        now = f"it's {later.value}" if later.value.startswith("not ") else later.value
        question = f"Earlier you said {earlier.value}, and now that {now}. Which is correct right now?"
        out.questions.append(question)
        out.reply = " ".join([*parts, question])
        return out

    remaining = remaining_steps(u, policy)
    exhausted = bool(policy and policy.customer_steps and not remaining)
    question = missing[0].question if missing else None
    if remaining and not (reason_code == "financial_security_risk" and "recognise" in getattr(u.details.get("charge_type"), "value", "")):
        step = remaining[0]
        out.suggested_steps.append(step.key)
        out.citations.append(step.statement)
        if step.key == "check_statement":
            parts.append(f"Could you {step.text}?")
            out.questions.append(parts[-1])
            question = None
        else:
            lead = {"account_recovery": "If you haven't already, please", "check_tracking": "You can" if u.primary_intent == "order_status" else "Please",
                    "check_return_options": "You can", "check_membership_settings": "You can", "check_delivery_location": "First, please"}.get(step.key, "Please")
            parts.append(f"{lead} {step.text}.")

    if u.primary_intent == "account_or_access" and "email" in getattr(u.details.get("signin_symptom"), "value", "") and "check_spam" not in u.attempted:
        # Asked as a question: approved policy does not contain a spam-folder instruction.
        spam = "Have you had a chance to look in your spam or junk folder for it?"
        out.questions.append(spam)
        parts.append(spam)

    for intent in u.secondary_intents:
        other = library.for_intent(intent)
        if not other:
            continue
        if u.primary_intent in {"damaged_item_or_package", "missing_or_wrong_item", "delivered_not_received", "delivery_late"} and intent == "return_or_refund":
            continue  # handled by the requested-outcome sentence below
        step = next((item for item in remaining_steps(u, other) if item.key not in out.suggested_steps), None)
        if step:
            out.suggested_steps.append(step.key)
            out.citations.append(step.statement)
            sensitive = f", as {HANDOFF[intent]}" if intent in {"payment_or_charge", "account_or_access"} else ""
            parts.append(f"For {TOPIC[intent]}, please {step.text}{sensitive}.")
        elif intent in HANDOFF:
            out.citations.append(other.statements[-1].id)
            parts.append(f"For {TOPIC[intent]}, {HANDOFF[intent]}.")

    wants = [item for item in u.requested if item in {"a refund", "a replacement"}]
    if wants and u.primary_intent != "return_or_refund" and policy:
        parts.append(f"I can't confirm {' or '.join(wants)} in this conversation; a specialist has to review that first.")
        out.citations.append(policy.statements[-1].id)
    elif decision == "HUMAN_REVIEW" or exhausted:
        handoff = HANDOFF.get(u.primary_intent, f"a specialist needs to review {TOPIC[u.primary_intent]}")
        parts.append(f"If that doesn't help, {handoff}." if out.suggested_steps and u.primary_intent in {"account_or_access", "order_status"}
                     else f"If it still isn't there, {handoff}." if out.suggested_steps and u.primary_intent == "delivered_not_received" else _cap(handoff) + ".")
        if policy:
            out.citations.append(policy.statements[-1].id)

    if question and len(out.questions) < 2:
        if u.primary_intent == "order_status" and out.suggested_steps and decision != "HUMAN_REVIEW":
            question = "If it's still unclear, what does the latest update say, and which date does it show?"
        out.questions.append(question)
        parts.append(question)
    elif u.primary_intent in {"damaged_item_or_package", "missing_or_wrong_item"} and decision == "DRAFT_READY" and not wants:
        preference = "Are you hoping for a replacement or a refund? A specialist reviews that request before anything is agreed."
        out.questions.append("Are you hoping for a replacement or a refund?")
        out.citations.append(policy.statements[-1].id)
        parts.append(preference)
    for intent in [u.primary_intent, *u.secondary_intents]:
        if intent in SECURITY:
            parts.append(SECURITY[intent])
            break
    out.citations = list(dict.fromkeys(out.citations))
    out.reply = " ".join(parts)
    return out
