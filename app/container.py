from fastapi import Depends
from app.auth import Operator, get_operator
from functools import lru_cache
import ollama

from app.config import get_settings
from app.db.session import get_db

from app.services.case_service import CaseService
from app.services.support_service import SupportService
from app.services.case_event_service import CaseEventService
from src.escalation.policy import EscalationPolicy
from src.generation.generator import ResponseGenerator
from src.generation.ollama_provider import OllamaProvider
from src.generation.config import GenerationConfig
from src.generation.chat_clients import BoundedChatClient, OpenAICompatibleChatClient
from src.generation.openai_compatible_provider import OpenAICompatibleProvider
from src.generation.bedrock_provider import BedrockConverseChatClient, BedrockProvider
from src.generation.response_policy import ResponsePolicy
from src.intents.llm_classifier import LLMIntentClassifier
from src.intents.synthetic_demo_classifier import SyntheticDemoClassifier
from src.pipeline.agent import SupportAgent
from src.knowledge.synthetic_orders import SyntheticOrderLookup
from src.retrieval.tfidf_retriever import TfidfRetriever

from app.repositories.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWork,
)
@lru_cache(maxsize=1)
def get_ai_agent() -> SupportAgent:
    settings = get_settings()
    if settings.demo_mode:
        classifier = SyntheticDemoClassifier(
            "demo/synthetic_cases.json",
            LLMIntentClassifier(model_name=settings.ollama_model, client=object(), fallback_threshold=0.0),
        )
        provider = None  # Replies are composed from approved policy; no model output is simulated.
    else:
        if settings.model_provider == "ollama":
            raw_client = ollama.Client(host=settings.ollama_host, timeout=settings.inference_timeout_seconds)
            model_name = settings.ollama_model
            chat_client = BoundedChatClient(raw_client, settings.inference_concurrency, settings.inference_timeout_seconds)
            provider = OllamaProvider(GenerationConfig(model=model_name, host=settings.ollama_host, max_tokens=settings.inference_max_tokens), client=chat_client)
        elif settings.model_provider == "bedrock":
            model_name = settings.bedrock_model_id
            raw_client = BedrockConverseChatClient(settings.aws_region, settings.inference_timeout_seconds)
            chat_client = BoundedChatClient(raw_client, settings.inference_concurrency, settings.inference_timeout_seconds)
            provider = BedrockProvider(chat_client, model_name, settings.inference_max_tokens)
        else:
            model_name = settings.hosted_model or ""
            raw_client = OpenAICompatibleChatClient(settings.hosted_base_url or "", settings.hosted_api_key.get_secret_value() if settings.hosted_api_key else "", settings.inference_timeout_seconds, settings.hosted_json_mode)
            chat_client = BoundedChatClient(raw_client, settings.inference_concurrency, settings.inference_timeout_seconds)
            provider = OpenAICompatibleProvider(chat_client, model_name, settings.inference_max_tokens)
        classifier = LLMIntentClassifier(model_name=model_name, client=chat_client)
    return SupportAgent(
        classifier=classifier,
        retriever=TfidfRetriever(settings.retrieval_path),
        generator=ResponseGenerator(provider),
        escalation_policy=EscalationPolicy(),
        response_policy=ResponsePolicy(),
        order_lookup=SyntheticOrderLookup(enabled=settings.demo_mode),
    )


def get_support_service(
    db=Depends(get_db),
    operator: Operator = Depends(get_operator),
) -> SupportService:
    """
    Build the production support service graph.

    The database session is request-scoped. AI components remain
    independent of persistence, while the case repository owns
    database interaction.
    """
    agent = get_ai_agent()

    # -------------------------
    # Persistence
    # -------------------------

    unit_of_work = SqlAlchemyUnitOfWork(session=db, workspace_id=operator.workspace_id)
    case_service = CaseService(
            unit_of_work=unit_of_work,
        )
    case_event_service = CaseEventService(
        unit_of_work=unit_of_work,
)

    # -------------------------
    # Application service
    # -------------------------

    return SupportService(
        agent=agent,
        case_service=case_service,
        workspace_id=operator.workspace_id,
    )



def get_case_event_service(
    db=Depends(get_db),
    operator: Operator = Depends(get_operator),
) -> CaseEventService:
    unit_of_work = SqlAlchemyUnitOfWork(session=db, workspace_id=operator.workspace_id)

    return CaseEventService(
        unit_of_work=unit_of_work,
    )

def get_case_service(
    db=Depends(get_db),
    operator: Operator = Depends(get_operator),
) -> CaseService:
    unit_of_work = SqlAlchemyUnitOfWork(session=db, workspace_id=operator.workspace_id)

    return CaseService(
        unit_of_work=unit_of_work,
    )
