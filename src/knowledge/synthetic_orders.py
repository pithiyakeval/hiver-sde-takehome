"""Read-only, explicitly scoped fictional order evidence."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "demo" / "synthetic_orders.json"
REFERENCE = re.compile(r"\bSYN-\d{4}\b", re.I)


@dataclass(frozen=True)
class VerifiedSyntheticFact:
    evidence_id: str
    reference: str
    status: str
    last_event: str
    version: str
    provenance: str


class SyntheticOrderLookup:
    def __init__(self, path: str | Path = DEFAULT_PATH, *, enabled: bool = False) -> None:
        self.enabled = enabled
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not payload.get("version") or not payload.get("provenance") or payload.get("workspace_id") != "demo":
            raise ValueError("Synthetic order fixture requires version, provenance and demo workspace")
        self.version = payload["version"]
        self.provenance = payload["provenance"]
        self.workspace_id = payload["workspace_id"]
        self.orders = {row["reference"]: row for row in payload["orders"]}
        if len(self.orders) != len(payload["orders"]):
            raise ValueError("Duplicate synthetic order reference")

    def lookup(self, workspace_id: str | None, text: str) -> list[VerifiedSyntheticFact]:
        if not self.enabled or workspace_id != self.workspace_id:
            return []
        found = []
        for reference in dict.fromkeys(value.upper() for value in REFERENCE.findall(text)):
            row = self.orders.get(reference)
            if row:
                found.append(VerifiedSyntheticFact(
                    evidence_id=f"synthetic-order-{reference}-v{self.version}", reference=reference,
                    status=row["status"], last_event=row["last_event"], version=self.version,
                    provenance=self.provenance,
                ))
        return found[:2]
