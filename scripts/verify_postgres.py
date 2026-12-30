"""Run disposable PostgreSQL migration and persistence checks locally.

Requires PostgreSQL 17 binaries on PATH and the pinned psycopg driver.
Never points at an external database.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def run(*args: str, env: dict[str, str] | None = None) -> None:
    # PostgreSQL server children retain inherited pipe handles on Windows;
    # capturing pg_ctl output can block forever after the command exits.
    server_command = Path(args[0]).stem == "pg_ctl"
    result = subprocess.run(
        args, cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL if server_command else subprocess.PIPE,
        stderr=subprocess.DEVNULL if server_command else subprocess.PIPE,
        text=True, timeout=90,
    )
    if result.returncode:
        raise RuntimeError(f"{' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")


# Search, sorting, activity, rejection and Copilot through the real API, on this database.
WORKSPACE_CHECK = '''
from fastapi.testclient import TestClient
from app.main import app
api = TestClient(app)
def ok(response):
    assert response.status_code == 200, response.text
    return response.json()
base = "/api/v1/support"
case = ok(api.post(f"{base}/analyze", json={"customer_message": "Where can I see the latest status of my fictional order?"}, headers={"Idempotency-Key": "postgres-check-01"}))
found = ok(api.get(f"{base}/cases", params={"q": "FICTIONAL order", "sort": "updated"}))
assert [item["case_id"] for item in found] == [case["case_id"]], found
assert ok(api.get(f"{base}/cases", params={"q": "100%_nothing"})) == []
assert ok(api.post(f"{base}/cases/{case['case_id']}/copilot", json={"command": "summarize"}))["supported"]
stale = api.post(f"{base}/cases/{case['case_id']}/reject", json={"expected_revision": 9, "reason": "Outdated"})
assert stale.status_code == 409, stale.text
assert ok(api.post(f"{base}/cases/{case['case_id']}/reject", json={"expected_revision": 1, "reason": "Wrong policy"}))["status"] == "ESCALATED"
assert ok(api.get(f"{base}/activity"))[0]["event_type"] == "DRAFT_REJECTED"
'''


def main() -> None:
    for name in ("initdb", "pg_ctl"):
        if not shutil.which(name):
            raise RuntimeError(f"{name} is required for the isolated PostgreSQL check")
    with tempfile.TemporaryDirectory(prefix="hiver-pg-") as directory:
        data = Path(directory) / "cluster"
        log = Path(directory) / "postgres.log"
        run("initdb", "-D", str(data), "--auth-local=trust", "--auth-host=trust", "--username=postgres", "--no-instructions")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        started = False
        try:
            run("pg_ctl", "start", "-D", str(data), "-o", f"-h 127.0.0.1 -p {port}", "-l", str(log), "-w")
            started = True
            dsn = f"postgresql+psycopg://postgres@127.0.0.1:{port}/postgres"
            env = {**os.environ, "DATABASE_URL": dsn, "ENVIRONMENT": "test"}
            run(sys.executable, "-m", "alembic", "upgrade", "head", env=env)
            run(sys.executable, "-m", "alembic", "check", env=env)
            run(sys.executable, "-m", "alembic", "downgrade", "base", env=env)
            run(sys.executable, "-m", "alembic", "upgrade", "48f046c88ea9", env=env)
            native_dsn = f"postgresql://postgres@127.0.0.1:{port}/postgres"
            with psycopg.connect(native_dsn) as connection:
                connection.execute("""INSERT INTO support_cases
                    (id, case_id, customer_message, status, intent, intent_confidence,
                     classification_reason, draft_response, generation_model, grounded,
                     should_escalate, escalation_reason, created_at, updated_at)
                     VALUES ('legacy-pg', 'CASE-LEGACY-PG', 'My parcel is missing', 'ESCALATED',
                     'delivered_not_received', 0.9, 'fixture', 'Please contact support', 'fixture',
                     true, true, 'Customer reports a delivery marked as delivered', now(), now())""")
            run(sys.executable, "-m", "alembic", "upgrade", "head", env=env)
            run(sys.executable, "-m", "alembic", "check", env=env)
            with psycopg.connect(native_dsn) as connection:
                row = connection.execute("SELECT escalation_reason_code, workspace_id FROM support_cases WHERE case_id='CASE-LEGACY-PG'").fetchone()
                assert row == ("delivered_not_received", "demo"), row
                connection.execute("INSERT INTO analysis_requests (workspace_id, request_key, fingerprint, created_at) VALUES ('demo', 'restart-check', 'fixture', now())")
            run("pg_ctl", "restart", "-D", str(data), "-o", f"-h 127.0.0.1 -p {port}", "-l", str(log), "-w")
            with psycopg.connect(native_dsn) as connection:
                assert connection.execute("SELECT count(*) FROM support_cases WHERE case_id='CASE-LEGACY-PG'").fetchone()[0] == 1
                assert connection.execute("SELECT count(*) FROM analysis_requests WHERE request_key='restart-check'").fetchone()[0] == 1
                connection.execute("""INSERT INTO support_cases
                    (id, case_id, workspace_id, customer_message, status, intent, intent_confidence,
                     classification_reason, draft_response, generation_model, grounded,
                     should_escalate, escalation_reason, escalation_reason_code,
                     classification_ms, retrieval_ms, generation_ms, escalation_ms, total_ms,
                     created_at, updated_at)
                     VALUES ('race-pg', 'CASE-RACE-PG', 'demo', 'Synthetic race fixture',
                     'READY_FOR_REVIEW', 'order_status', 0.9, 'fixture', 'Please check the details',
                     'fixture', true, false, 'fixture', 'policy_pass', 1, 1, 1, 1, 4, now(), now())""")

            run(sys.executable, "-c", WORKSPACE_CHECK, env={**env, "PYTHONPATH": str(ROOT), "DEMO_MODE": "true", "RETRIEVAL_DATA_PATH": "demo/synthetic_retrieval.csv", "API_KEY": "", "OPERATOR_KEYS_JSON": ""})

            def approve_once() -> int:
                with psycopg.connect(native_dsn) as connection:
                    row = connection.execute("""UPDATE support_cases SET status='AUTO_HANDLED'
                        WHERE case_id='CASE-RACE-PG' AND status='READY_FOR_REVIEW'
                        RETURNING case_id""").fetchone()
                    return int(row is not None)

            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(lambda _: approve_once(), range(2))) == [0, 1]

            with psycopg.connect(native_dsn) as connection:
                connection.execute("UPDATE support_cases SET status='RESOLVED' WHERE case_id='CASE-RACE-PG'")
                connection.execute("""INSERT INTO case_events
                    (id, case_id, event_type, actor, metadata, created_at)
                    VALUES ('rollback-event', 'CASE-RACE-PG', 'CASE_RESOLVED', 'fixture', '{}', now())""")
                connection.rollback()
                assert connection.execute("SELECT status FROM support_cases WHERE case_id='CASE-RACE-PG'").fetchone()[0] == "AUTO_HANDLED"
                assert connection.execute("SELECT count(*) FROM case_events WHERE id='rollback-event'").fetchone()[0] == 0
            print("PostgreSQL fresh upgrade, parity, rollback, legacy fixture upgrade, restart persistence, workspace API, conditional race, and transaction rollback passed")
        finally:
            if started:
                subprocess.run(["pg_ctl", "stop", "-D", str(data), "-m", "immediate", "-w"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)


if __name__ == "__main__":
    main()
