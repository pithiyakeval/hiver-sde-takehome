"""Two-phase synthetic smoke test; operator restarts API between phases.

Use only after explicit deployment approval. Reads secrets from environment and
stores only a fictional case ID in the ignored artifacts directory.
"""

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "artifacts" / "deployment_smoke_state.json"
MESSAGE = "Where can I see the latest status of my fictional order?"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("before", "after"))
    args = parser.parse_args()
    base = os.environ["API_BASE_URL"].rstrip("/")
    token = os.environ["SMOKE_REVIEWER_TOKEN"]
    foreign = os.environ["SMOKE_FOREIGN_TOKEN"]
    key = os.environ.get("API_KEY")
    common = {"X-API-Key": key} if key else {}
    own = {**common, "Authorization": f"Bearer {token}"}
    other = {**common, "Authorization": f"Bearer {foreign}"}
    with httpx.Client(timeout=90) as client:
        for path in ("/health/live", "/health/ready"):
            response = client.get(base + path)
            response.raise_for_status()
        if args.phase == "before":
            response = client.post(base + "/api/v1/support/analyze", headers={**own, "Idempotency-Key": f"smoke-{uuid4()}"}, json={"customer_message": MESSAGE})
            response.raise_for_status()
            case_id = response.json()["case_id"]
            assert client.get(base + f"/api/v1/support/cases/{case_id}", headers=other).status_code == 404
            events = client.get(base + f"/api/v1/support/cases/{case_id}/events", headers=own)
            events.raise_for_status()
            assert events.json() and events.json()[0]["event_type"] == "CASE_CREATED"
            STATE.parent.mkdir(exist_ok=True)
            STATE.write_text(json.dumps({"case_id": case_id}), encoding="utf-8")
            print("Before-restart smoke passed; restart the API, then run the after phase")
        else:
            case_id = json.loads(STATE.read_text(encoding="utf-8"))["case_id"]
            response = client.get(base + f"/api/v1/support/cases/{case_id}", headers=own)
            response.raise_for_status()
            assert response.json()["customer_message"] == MESSAGE
            assert client.get(base + f"/api/v1/support/cases/{case_id}", headers=other).status_code == 404
            events = client.get(base + f"/api/v1/support/cases/{case_id}/events", headers=own)
            events.raise_for_status()
            assert events.json()
            ui = os.environ.get("UI_BASE_URL")
            if ui:
                client.get(ui.rstrip("/") + "/").raise_for_status()
            print("After-restart persistence, access isolation, audit, and optional UI availability passed")


if __name__ == "__main__":
    main()
