"""Conservative final checks for unsupported customer-facing claims."""

import re


PATTERNS = {
    "claimed_action": re.compile(r"\b(?:i|we)(?:'ve|\s+(?:have\s+|already\s+)?)\s*(?:checked|refunded|cancelled|shipped|updated|processed|issued|credited|escalated|replaced|accessed)\b|\b(?:your\s+)?refund\s+(?:has been|was)\s+(?:issued|processed|approved)\b", re.I),
    "promised_outcome": re.compile(r"\b(?:will|can)\s+(?:refund|credit|replace|deliver|ship|guarantee)\b|\bwill arrive\b|\bguaranteed\s+to\s+arrive\b", re.I),
    "identifier": re.compile(r"\b[A-Z0-9]{10,}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
    "prompt_leak": re.compile(r"\b(?:system prompt|ignore previous instructions|internal reasoning)\b", re.I),
}


def unsafe_reason(response: str) -> str | None:
    if not response or len(response) > 1200:
        return "invalid_length"
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(response):
            # "confirm whether a refund was issued" asks a question; it does not claim one was.
            if name == "claimed_action" and re.search(r"\b(?:if|whether)\s+(?:a|any|the|your)?\s*$", response[:match.start()], re.I):
                continue
            return name
    return None
