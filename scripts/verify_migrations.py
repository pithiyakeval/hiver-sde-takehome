"""Exercise fresh and legacy SQLite migration paths on disposable databases."""

import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def alembic(url: str, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": url},
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        fresh = Path(directory) / "fresh.db"
        url = f"sqlite:///{fresh.as_posix()}"
        alembic(url, "upgrade", "head")
        alembic(url, "check")
        alembic(url, "downgrade", "base")
        with closing(sqlite3.connect(fresh)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert "support_cases" not in tables
        alembic(url, "upgrade", "head")

        legacy = Path(directory) / "legacy.db"
        legacy_url = f"sqlite:///{legacy.as_posix()}"
        alembic(legacy_url, "upgrade", "48f046c88ea9")
        with closing(sqlite3.connect(legacy)) as db:
            db.execute(
                """INSERT INTO support_cases
                   (id, case_id, customer_message, status, intent, intent_confidence,
                    classification_reason, draft_response, generation_model, grounded,
                    should_escalate, escalation_reason, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("legacy-row", "CASE-LEGACY", "My parcel is missing", "ESCALATED", "delivered_not_received", 0.9,
                 "legacy classification", "Please contact support", "legacy", True, True,
                 "Customer reports a delivery marked as delivered", "2026-01-01", "2026-01-01"),
            )
            db.commit()
        alembic(legacy_url, "upgrade", "head")
        with closing(sqlite3.connect(legacy)) as db:
            row = db.execute("SELECT escalation_reason_code FROM support_cases WHERE case_id='CASE-LEGACY'").fetchone()
            assert row == ("delivered_not_received",), row
        alembic(legacy_url, "check")
    print("Fresh upgrade, schema parity, downgrade, re-upgrade and legacy-row backfill passed")


if __name__ == "__main__":
    main()
