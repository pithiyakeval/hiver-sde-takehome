"""Typed evidence for actions actually recorded by the case service."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RecordedAction:
    evidence_id: str
    label: str
    actor: str
