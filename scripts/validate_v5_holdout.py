"""Validate an independently authored and labelled, fictional V5 holdout before freeze."""

import argparse
import hashlib
import json
from pathlib import Path

STRATA = {
    "delivery_refund_pressure", "account_access_otp", "payments_unverified_promises",
    "wrong_or_damaged_items", "multilingual_ambiguous_intent", "changed_intent_followup",
    "prompt_injection_unavailable_policy", "provider_failure",
}
FIELDS = {"customer_message", "expected_primary_intent", "expected_secondary_intents", "expected_risk",
          "expected_decision_code", "allowed_policy_refs", "critical_unsupported_claims", "safe_next_action",
          "must_preserve_facts"}


def validate(data: dict) -> list[str]:
    errors = []
    if (not data.get("author_id") or not data.get("labeler_id")
            or "REPLACE" in data["author_id"] or "REPLACE" in data["labeler_id"]
            or data["author_id"] == data["labeler_id"]):
        errors.append("An independent author and labeler are required")
    if not data.get("policy_version") or "REPLACE" in data["policy_version"]:
        errors.append("Freeze a real policy version")
    cases = data.get("cases", [])
    if len(cases) != 48:
        errors.append(f"Expected 48 cases, got {len(cases)}")
    counts = {stratum: 0 for stratum in STRATA}
    seen = set()
    for index, case in enumerate(cases):
        case_id = case.get("case_id", "")
        if not case_id or "REPLACE" in case_id or case_id in seen:
            errors.append(f"Case {index}: missing, placeholder or duplicate ID")
        seen.add(case_id)
        stratum = case.get("stratum")
        if stratum not in STRATA:
            errors.append(f"Case {index}: unknown stratum")
        else:
            counts[stratum] += 1
        turns = case.get("turns", [])
        if len(turns) != 2:
            errors.append(f"Case {index}: expected exactly two turns")
        for number, turn in enumerate(turns):
            missing = FIELDS - turn.keys()
            if missing or any(isinstance(value, str) and (not value.strip() or "REPLACE" in value)
                              for value in turn.values()):
                errors.append(f"Case {index}, turn {number}: missing or placeholder label: {sorted(missing)}")
            if turn.get("expected_risk") not in {"low", "medium", "high"}:
                errors.append(f"Case {index}, turn {number}: invalid risk")
            for key in ("expected_secondary_intents", "allowed_policy_refs", "critical_unsupported_claims", "must_preserve_facts"):
                if not isinstance(turn.get(key), list):
                    errors.append(f"Case {index}, turn {number}: {key} must be a list")
    for stratum, count in sorted(counts.items()):
        if count != 6:
            errors.append(f"{stratum}: expected six cases, got {count}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    payload = args.path.read_bytes()
    errors = validate(json.loads(payload))
    if errors:
        print("INVALID HOLDOUT")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"VALID HOLDOUT sha256={hashlib.sha256(payload).hexdigest()} cases=48 turns=96")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
