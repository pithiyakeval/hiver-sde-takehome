"""Exact-match labels for authored fictional examples; freeform text falls back."""

import json
from pathlib import Path

from src.intents.llm_classifier import SUPPORTED_INTENTS
from src.intents.models import IntentPrediction


class SyntheticDemoClassifier:
    def __init__(self, source: str | Path, fallback):
        payload = json.loads(Path(source).read_text(encoding="utf-8"))
        if payload.get("version") != "2":
            raise ValueError("Unsupported synthetic fixture version")
        self.labels = {}
        for case in payload["cases"]:
            if case["intent"] not in SUPPORTED_INTENTS:
                raise ValueError("Unknown synthetic intent")
            self.labels[self._normalize(case["customer_text"])] = case["intent"]
        self.fallback = fallback

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(text.casefold().split())

    def predict(self, text: str) -> IntentPrediction:
        intent = self.labels.get(self._normalize(text))
        if intent:
            return IntentPrediction(intent, 1.0, "Exact match to an authored synthetic fixture; not a calibrated model score.")
        return self.fallback.predict(text)
