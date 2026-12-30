from dataclasses import dataclass
from typing import List

@dataclass(frozen=True)
class RetrievedExample:
    customer_text:str
    historical_response:str
    similarity:float

    def __post_init__(self) -> None:
        # Cosine similarity of identical text can round to 1.0000000000000002, which the
        # database constraint and API schema both reject. Bound it where it enters the domain.
        value = float(self.similarity)
        if value != value:
            raise ValueError("similarity must be a number")
        object.__setattr__(self, "similarity", min(1.0, max(0.0, value)))

@dataclass(frozen=True)
class GenerationInput:
    customer_message:str
    intent:str
    retrieved_examples:List[RetrievedExample]
    conversation_history:List[str] | None = None

@dataclass(frozen=True)
class GenerationResult:
    draft_response:str
    model:str
    grounded:bool
    failure_reason:str | None = None
    citations:tuple[str, ...] = ()
