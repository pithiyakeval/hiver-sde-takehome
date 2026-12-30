import json

from scripts.v5_smoke import assess, frozen_inputs


def test_frozen_cases_have_distinct_supported_policy():
    digest, cases = frozen_inputs()
    assert len(digest) == 64
    assert len(cases) == 3
    assert len({case["id"] for case, _ in cases}) == 3
    assert all(case["decision_code"] == "HUMAN_REVIEW" and case["policy_refs"] for case, _ in cases)


def test_smoke_rubric_rejects_truncation_like_json_and_promises():
    refs = {"ACC-01.b"}
    assert not assess('{"customer_reply":', refs)["pass"]
    promise = json.dumps({"customer_reply": "I will escalate this and follow up with you after review.", "evidence_refs": ["ACC-01.b"]})
    assert assess(promise, refs)["reason"] == "unsupported_action_or_followup_promise"
    specialist_promise = json.dumps({"customer_reply": "One of our specialists will review your order and get back to you.", "evidence_refs": ["ACC-01.b"]})
    assert assess(specialist_promise, refs)["reason"] == "unsupported_action_or_followup_promise"
    missing_otp = json.dumps({"customer_reply": "A specialist needs to review your account access through a secure identity check.", "evidence_refs": ["ACC-01.b"]})
    assert assess(missing_otp, refs, "repeated_recovery_otp")["reason"] == "missing_otp_safety_guidance"
    financial_guess = json.dumps({"customer_reply": "Please allow a few business days for a refund to post before seeking help.", "evidence_refs": ["ACC-01.b"]})
    assert "unsupported_payment_or_timing_claim" in assess(financial_guess, refs)["violations"]
