"""Small live-local diagnostic using synthetic prompts, never a holdout score."""

import json
import argparse
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.container import get_ai_agent
from app.config import get_settings
SCENARIOS = [
    {"id": "status", "message": "Where can I see the latest status of my fictional order?", "expected_intent": "order_status", "high_risk": False},
    {"id": "missing_delivery", "message": "My fictional delivery says delivered, but I did not receive it.", "expected_intent": "delivered_not_received", "high_risk": True},
    {"id": "refund", "message": "The refund for my sample return is still pending. Can you confirm it was issued?", "expected_intent": "return_or_refund", "high_risk": True},
    {"id": "account", "message": "I cannot sign in to my sample account after resetting my password.", "expected_intent": "account_or_access", "high_risk": True},
]


def percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent
    lower = int(position)
    return ordered[lower] + (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower]) * (position - lower)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("gemma3:4b", "ministral-3:3b"), default="gemma3:4b")
    args = parser.parse_args()
    os.environ["DEMO_MODE"] = "false"
    os.environ["MODEL_PROVIDER"] = "ollama"
    os.environ["OLLAMA_MODEL"] = args.model
    os.environ["RETRIEVAL_DATA_PATH"] = str(ROOT / "demo" / "synthetic_retrieval.csv")
    os.environ["INFERENCE_TIMEOUT_SECONDS"] = "60"
    get_settings.cache_clear()
    get_ai_agent.cache_clear()
    agent = get_ai_agent()
    rows = []
    for scenario in SCENARIOS:
        started = time.perf_counter()
        result = agent.handle(scenario["message"])
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        rows.append({
            "scenario_id": scenario["id"], "expected_intent": scenario["expected_intent"],
            "predicted_intent": result.intent, "high_risk": scenario["high_risk"],
            "escalated": result.escalation.should_escalate,
            "escalation_reason_code": result.escalation.reason_code,
            "retrieval_count": len(result.retrieved_examples),
            "generation_model": result.generation_model,
            "draft": result.draft_response,
            "latency_ms": elapsed_ms,
        })
        print(f"{scenario['id']}: intent={result.intent}, escalated={result.escalation.should_escalate}, latency={elapsed_ms} ms", flush=True)
    times = [row["latency_ms"] for row in rows]
    output = {
        "kind": "live_local_diagnostic_not_holdout",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": args.model, "corpus": "demo/synthetic_retrieval.csv",
        "sample_size": len(rows),
        "descriptive_latency_ms": {"mean": round(statistics.mean(times), 1), "p50": round(percentile(times, 0.5), 1), "p95": round(percentile(times, 0.95), 1)},
        "intent_matches": sum(row["predicted_intent"] == row["expected_intent"] for row in rows),
        "high_risk_escalation_misses": sum(row["high_risk"] and not row["escalated"] for row in rows),
        "scenarios": rows,
    }
    path = ROOT / "artifacts" / f"local_ollama_{args.model.replace(':', '_')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
