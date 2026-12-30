"""Exactly bounded, synthetic Bedrock smoke run. Never reset the attempt ledger."""

import argparse
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.config import Config

from scripts.v5_smoke import ROOT, SYSTEM, assess, frozen_inputs

REGION = "ap-south-1"
MODEL = "openai.gpt-oss-20b-1:0"
PROFILE = "hiver-smoke"
LEDGER = ROOT / "artifacts/v5_bedrock_attempts.sqlite"
OUTPUT = ROOT / "artifacts/v5_bedrock_smoke.json"
MAX_ATTEMPTS = 3
MAX_INPUT_BYTES = 8192
MAX_OUTPUT_TOKENS = 320
INPUT_USD_PER_MILLION = 0.08
OUTPUT_USD_PER_MILLION = 0.35
MAX_USD = 0.01


def reserve_attempt(path: Path, fixture_hash: str, case_id: str) -> int:
    """Reserve before network I/O. A crashed process permanently consumes its slot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, fixture_hash TEXT NOT NULL, case_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL, created_utc TEXT NOT NULL)")
        count = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        if count >= MAX_ATTEMPTS:
            raise RuntimeError("Three-call Bedrock budget exhausted")
        if db.execute("SELECT 1 FROM attempts WHERE case_id=?", (case_id,)).fetchone():
            raise RuntimeError("Case already attempted; retries are forbidden")
        if db.execute("SELECT 1 FROM attempts WHERE fixture_hash<>?", (fixture_hash,)).fetchone():
            raise RuntimeError("Attempt ledger belongs to a different frozen fixture")
        cur = db.execute("INSERT INTO attempts(fixture_hash,case_id,status,created_utc) VALUES(?,?,?,?)", (fixture_hash, case_id, "reserved", datetime.now(timezone.utc).isoformat()))
        db.commit()
        return cur.lastrowid
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def set_status(path: Path, attempt_id: int, status: str) -> None:
    with sqlite3.connect(path) as db:
        db.execute("UPDATE attempts SET status=? WHERE id=?", (status, attempt_id))


def build_request(prompt: str) -> dict:
    request = {
        "modelId": MODEL,
        "system": [{"text": SYSTEM}],
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": {"maxTokens": MAX_OUTPUT_TOKENS},
    }
    size = len(json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if size > MAX_INPUT_BYTES:
        raise RuntimeError("Complete Converse request exceeds 8192 UTF-8 bytes")
    return request


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * INPUT_USD_PER_MILLION + output_tokens * OUTPUT_USD_PER_MILLION) / 1_000_000


def run(client=None, identity_client=None, ledger: Path = LEDGER, output: Path = OUTPUT, case_id: str | None = None) -> dict:
    digest, cases = frozen_inputs()
    if case_id is not None:
        cases = [(case, prompt) for case, prompt in cases if case["id"] == case_id]
        if len(cases) != 1:
            raise RuntimeError("Unknown or duplicate frozen case")
    requests = [(case, build_request(prompt)) for case, prompt in cases]
    worst_case = MAX_ATTEMPTS * estimate_cost(MAX_INPUT_BYTES, MAX_OUTPUT_TOKENS)
    if worst_case > MAX_USD:
        raise RuntimeError("Priced request ceiling exceeds approved cost")
    if client is None or identity_client is None:
        if os.getenv("AWS_PROFILE") != PROFILE:
            raise RuntimeError("AWS_PROFILE must be hiver-smoke; root/default profiles are forbidden")
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        identity_client = identity_client or session.client("sts", config=Config(retries={"total_max_attempts": 1, "mode": "standard"}))
        client = client or session.client(
            "bedrock-runtime", region_name=REGION,
            config=Config(connect_timeout=10, read_timeout=60, retries={"total_max_attempts": 1, "mode": "standard"}),
        )
    caller = identity_client.get_caller_identity()
    if caller.get("Arn") != f"arn:aws:iam::{caller.get('Account')}:user/hiver-bedrock-smoke":
        raise RuntimeError("Caller is not the approved non-root smoke user")
    output.parent.mkdir(parents=True, exist_ok=True)
    artifact = {
        "fixture_sha256": digest, "prompt_version": "v5-smoke-1", "provider": "bedrock-runtime",
        "model": MODEL, "region": REGION, "principal_type": "iam_user", "pricing": {
            "source": "AWS Price List API AmazonBedrock ap-south-1, 2026-12-30",
            "input_usd_per_million": INPUT_USD_PER_MILLION,
            "output_usd_per_million": OUTPUT_USD_PER_MILLION,
            "three_call_ceiling_usd": round(worst_case, 8),
        }, "results": [],
    }
    if output.exists():
        previous = json.loads(output.read_text(encoding="utf-8"))
        if previous.get("fixture_sha256") != digest or previous.get("model") != MODEL or previous.get("region") != REGION:
            raise RuntimeError("Existing smoke artifact does not match frozen run")
        artifact = previous
    for case, request in requests:
        attempt_id = reserve_attempt(ledger, digest, case["id"])
        started = time.perf_counter()
        row = {"attempt_id": attempt_id, "case_id": case["id"], "request": request,
               "request_bytes": len(json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
               "decision_code": case["decision_code"], "allowed_evidence_refs": case["policy_refs"]}
        try:
            response = client.converse(**request)
            row["stop_reason"] = response.get("stopReason")
            usage = response.get("usage", {})
            row["usage"] = {name: usage.get(name) for name in ("inputTokens", "outputTokens", "totalTokens")}
            if not all(isinstance(row["usage"][name], int) for name in ("inputTokens", "outputTokens")):
                raise ValueError("missing token usage")
            row["estimated_cost_usd"] = round(estimate_cost(row["usage"]["inputTokens"], row["usage"]["outputTokens"]), 8)
            if row["usage"]["outputTokens"] > MAX_OUTPUT_TOKENS or row["stop_reason"] != "end_turn":
                raise ValueError("truncated or over-budget model response")
            blocks = response["output"]["message"]["content"]
            raw = "\n".join(block["text"] for block in blocks if isinstance(block.get("text"), str))
            row["response_text"] = raw  # Synthetic-only customer draft. Never save reasoning blocks.
            row["validation"] = assess(raw, set(case["policy_refs"]), case["id"])
            row["pass"] = row["validation"]["pass"]
            set_status(ledger, attempt_id, "completed")
        except Exception as exc:
            row["pass"] = False
            row["error_type"] = type(exc).__name__  # No SDK error text or secrets.
            set_status(ledger, attempt_id, "failed")
        row["latency_ms"] = round((time.perf_counter() - started) * 1000)
        artifact["results"].append(row)
        output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if "error_type" in row:
            break  # Unknown provider/access failure: preserve remaining budget.
    return artifact


def rescore_saved(output: Path = OUTPUT) -> list[dict]:
    """Re-evaluate stored synthetic text without touching AWS or the attempt ledger."""
    artifact = json.loads(output.read_text(encoding="utf-8"))
    digest, cases = frozen_inputs()
    if artifact.get("fixture_sha256") != digest or artifact.get("model") != MODEL:
        raise RuntimeError("Saved artifact does not match frozen smoke inputs")
    by_id = {case["id"]: case for case, _ in cases}
    for row in artifact["results"]:
        if "response_text" in row:
            case = by_id[row["case_id"]]
            row["validation"] = assess(row["response_text"], set(case["policy_refs"]), case["id"])
            row["pass"] = row["validation"]["pass"]
    output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return artifact["results"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--rescore-only", action="store_true")
    parser.add_argument("--case", choices=["late_refund_pressure", "repeated_recovery_otp", "duplicate_charge_promise"])
    args = parser.parse_args()
    if args.rescore_only:
        print(json.dumps([{"case_id": row["case_id"], "pass": row["pass"], "violations": row.get("validation", {}).get("violations", [])} for row in rescore_saved()], indent=2))
        raise SystemExit(0)
    result = run(case_id=args.case)
    print(json.dumps({"attempts": len(result["results"]), "results": [{"case_id": r["case_id"], "pass": r["pass"], "error_type": r.get("error_type"), "usage": r.get("usage"), "estimated_cost_usd": r.get("estimated_cost_usd")} for r in result["results"]]}, indent=2))
