"""Versioned, approved support policy: the only source allowed to justify instructions."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "demo" / "approved_policies.json"


@dataclass(frozen=True)
class Statement:
    id: str
    text: str


@dataclass(frozen=True)
class CustomerStep:
    key: str
    statement: str
    text: str


@dataclass(frozen=True)
class RequiredInformation:
    key: str
    critical: bool
    label: str
    question: str


@dataclass(frozen=True)
class Policy:
    id: str
    version: str
    title: str
    effective_from: str
    intents: tuple[str, ...]
    statements: tuple[Statement, ...]
    customer_steps: tuple[CustomerStep, ...]
    required_information: tuple[RequiredInformation, ...]
    human_only: str

    @property
    def text(self) -> str:
        return " ".join(statement.text for statement in self.statements)


class PolicyLibrary:
    def __init__(self, path: str | Path = DEFAULT_PATH):
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not payload.get("approved_by") or not payload.get("provenance"):
            raise ValueError("Policy library needs an approver and provenance")
        self.provenance: str = payload["provenance"]
        self.policies = tuple(self._parse(item) for item in payload["policies"])
        ids = [statement.id for policy in self.policies for statement in policy.statements]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate policy statement ID")
        for policy in self.policies:
            known = {statement.id for statement in policy.statements}
            if any(step.statement not in known for step in policy.customer_steps):
                raise ValueError(f"{policy.id} has a customer step without a supporting statement")

    @staticmethod
    def _parse(item: dict) -> Policy:
        return Policy(
            id=item["id"], version=item["version"], title=item["title"],
            effective_from=item["effective_from"], intents=tuple(item["intents"]),
            statements=tuple(Statement(**row) for row in item["statements"]),
            customer_steps=tuple(CustomerStep(**row) for row in item["customer_steps"]),
            required_information=tuple(RequiredInformation(**row) for row in item["required_information"]),
            human_only=item["human_only"],
        )

    def for_intent(self, intent: str) -> Policy | None:
        return next((policy for policy in self.policies if intent in policy.intents), None)

    @staticmethod
    def relevance(policy: Policy, message: str) -> float:
        """Share of the customer's content words found in the policy. Descriptive, not a probability."""
        words = {word for word in re.findall(r"[a-z]{4,}", message.lower())}
        if not words:
            return 0.0
        body = (policy.title + " " + policy.text).lower()
        return round(sum(word in body for word in words) / len(words), 2)


@lru_cache(maxsize=1)
def get_policy_library() -> PolicyLibrary:
    return PolicyLibrary()
