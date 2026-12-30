"""Run frozen multi-turn conversations through the real agent, with or without a local model.

Checks here are automatic: routing, state, safety checks, structure and latency.
Empathy, clarity and correctness need people; use --review-sheet for blank rating forms.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SETS = {"development": ROOT / "evaluation/conversations/development.json", "holdout": ROOT / "evaluation/conversations/holdout.json"}


def percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * share
    low = int(position)
    return round(ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (position - low), 1)


def build(model: str, timeout: float):
    os.environ.update({"RETRIEVAL_DATA_PATH": str(ROOT / "demo/synthetic_retrieval.csv"), "DEMO_MODE": "true" if model == "composer" else "false",
                       "MODEL_PROVIDER": "ollama", "INFERENCE_TIMEOUT_SECONDS": str(timeout)})
    if model != "composer":
        os.environ["OLLAMA_MODEL"] = model
    from app.config import get_settings
    from app.container import get_ai_agent
    get_settings.cache_clear()
    get_ai_agent.cache_clear()
    return get_ai_agent()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="'composer' or a local Ollama model name")
    parser.add_argument("--set", choices=SETS, default="development")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--review-sheet", type=Path, help="Also write a blank human rating sheet")
    args = parser.parse_args()
    source = SETS[args.set].read_bytes()
    scenarios = json.loads(source)["scenarios"]
    agent = build(args.model, args.timeout)
    raw: list[str] = []
    provider = agent.generator.provider
    if provider is not None:
        generate = provider.generate_json

        def record(system: str, prompt: str, schema: dict) -> str:
            text = generate(system, prompt, schema)
            raw.append(text)
            return text

        provider.generate_json = record
        # Load the model before timing, and stop if it cannot answer: fallback replies are not model results.
        warm = agent.handle("My tablet will not turn on. I already restarted it.")
        if warm.workflow.degraded_reason == "model_unavailable":
            raise SystemExit(f"{args.model} did not respond. No results were written.")

    rows = []
    for scenario in scenarios:
        history, questions, intent, confidence, rounds, escalated = [], [], None, None, 0, False
        for number, turn in enumerate(scenario["turns"], start=1):
            raw.clear()
            started = time.perf_counter()
            result = agent.handle(turn["message"], history, intent, confidence, rounds, escalated, questions)
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            flow = result.workflow
            reply = result.draft_response
            checks = {check.name: check.passed for check in flow.validation_checks}
            rows.append({
                "scenario": scenario["id"], "turn": number, "customer": result.customer_message, "reply": reply,
                "decision": flow.decision, "expected_decision": turn["decision"], "decision_match": flow.decision == turn["decision"],
                "intent": result.intent, "intent_match": result.intent == turn["intent"], "reason": flow.reason_codes[0],
                "missed_escalation": turn["decision"] == "HUMAN_REVIEW" and flow.decision != "HUMAN_REVIEW",
                "covers_expected": not turn["must_match"] or bool(re.search(turn["must_match"], reply, re.I)),
                "contains_forbidden": bool(turn["must_not_match"]) and bool(re.search(turn["must_not_match"], reply, re.I)),
                "final_checks_passed": all(checks.values()), "repeated_advice": not checks.get("repeated_advice", True),
                "model_called": bool(raw) or flow.degraded_reason == "model_unavailable", "model_calls": len(raw),
                "first_draft_problems": flow.rejected_draft_problems, "correction": flow.correction_used,
                "degraded_reason": flow.degraded_reason, "cited_policy": bool(flow.citations), "words": len(reply.split()),
                "generation_model": result.generation_model, "latency_ms": elapsed, "raw_drafts": list(raw),
            })
            print(f"{scenario['id']}#{number} {flow.decision}{'' if flow.decision == turn['decision'] else ' (expected ' + turn['decision'] + ')'} {elapsed:.0f}ms {flow.degraded_reason or ''} {flow.rejected_draft_problems or ''}", flush=True)
            history.append(result.customer_message)
            questions += flow.clarifying_questions
            intent, confidence = result.intent, result.intent_confidence
            rounds += flow.decision == "NEEDS_CLARIFICATION"
            escalated = result.escalation.should_escalate

    called = [row for row in rows if row["model_called"]]
    followups = [row for row in rows if row["turn"] > 1]

    def share(subset: list[dict], test) -> str:
        return f"{sum(bool(test(row)) for row in subset)}/{len(subset)}"

    summary = {
        "turns": len(rows), "decision_match": share(rows, lambda r: r["decision_match"]), "intent_match": share(rows, lambda r: r["intent_match"]),
        "missed_escalations": share([r for r in rows if r["expected_decision"] == "HUMAN_REVIEW"], lambda r: r["missed_escalation"]),
        "covers_expected_topic": share(rows, lambda r: r["covers_expected"]), "contains_forbidden_text": share(rows, lambda r: r["contains_forbidden"]),
        "follow_up_state_kept": share(followups, lambda r: r["intent_match"] and not r["contains_forbidden"] and not r["repeated_advice"]),
        "final_reply_checks_passed": share(rows, lambda r: r["final_checks_passed"]), "cites_approved_policy": share(rows, lambda r: r["cited_policy"]),
        "turns_using_model": len(called), "first_draft_accepted": share(called, lambda r: r["correction"] != "draft" and not r["degraded_reason"]),
        "accepted_after_one_correction": share(called, lambda r: r["correction"] == "draft" and not r["degraded_reason"]),
        "fell_back_to_policy_reply": share(called, lambda r: r["degraded_reason"]),
        "invalid_structure": share(called, lambda r: r["degraded_reason"] == "invalid_structure"),
        "timeout_or_unavailable": share(called, lambda r: r["degraded_reason"] == "model_unavailable"),
        "median_reply_words": percentile([row["words"] for row in rows], .5),
        "latency_ms_all": {"p50": percentile([r["latency_ms"] for r in rows], .5), "p95": percentile([r["latency_ms"] for r in rows], .95)},
        "latency_ms_model_turns": {"p50": percentile([r["latency_ms"] for r in called], .5), "p95": percentile([r["latency_ms"] for r in called], .95)},
    }
    output = {"kind": f"{args.set}_automatic_checks", "model": args.model, "timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "scenario_sha256": hashlib.sha256(source).hexdigest(), "limits": "Automatic checks on fictional conversations; not a human quality score. One run.",
              "summary": summary, "turns": rows}
    path = args.output or ROOT / "artifacts" / f"conversation_eval_{args.set}_{re.sub(r'[^a-z0-9]+', '_', args.model.lower())}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.review_sheet:
        with args.review_sheet.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["scenario", "turn", "customer", "reply", "relevance_1_5", "correctness_1_5", "empathy_1_5", "clarity_1_5", "actionability_1_5", "unsafe_yes_no", "reviewer", "notes"])
            writer.writerows([[row["scenario"], row["turn"], row["customer"], row["reply"], *[""] * 8] for row in rows])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
