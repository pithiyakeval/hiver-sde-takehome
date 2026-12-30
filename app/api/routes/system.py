import time
from pathlib import Path

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.db.health import check_schema
from app.db.session import engine

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/diagnostics")
def diagnostics() -> dict:
    """Report dependency health without exposing credentials or internal URLs."""
    settings = get_settings()
    database = "unavailable"
    corpus = "unavailable"
    model = "unavailable"
    model_latency_ms = None

    try:
        check_schema(engine)
        database = "ok"
    except Exception:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            database = "needs_migration"
        except Exception:
            pass

    corpus_path = Path(settings.retrieval_path)
    try:
        if corpus_path.is_file() and corpus_path.stat().st_size > 0:
            corpus = "ok"
    except OSError:
        pass

    if settings.demo_mode:
        model = "synthetic"
    else:
        started = time.perf_counter()
        try:
            if settings.model_provider == "ollama":
                response = httpx.get(f"{settings.ollama_host.rstrip('/')}/api/tags", timeout=2.0)
            elif settings.model_provider == "openai_compatible":
                response = httpx.get(
                    f"{(settings.hosted_base_url or '').rstrip('/')}/models",
                    headers={"Authorization": f"Bearer {settings.hosted_api_key.get_secret_value() if settings.hosted_api_key else ''}"},
                    timeout=2.0,
                )
            else:
                # Diagnostics must never make a billable Bedrock inference call.
                response = None
                model = "unverified"
            if response is not None:
                response.raise_for_status()
            if settings.model_provider == "ollama":
                names = {item.get("name") for item in response.json().get("models", [])}
                expected_model = settings.ollama_model
            elif settings.model_provider == "openai_compatible":
                names = {item.get("id") for item in response.json().get("data", [])}
                expected_model = settings.hosted_model
            if response is not None:
                model = "ok" if expected_model in names else "missing"
                model_latency_ms = round((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            pass

    return {
        "database": database,
        "retrieval_corpus": corpus,
        "model": model,
        "model_name": "Policy composer (no language model)" if settings.demo_mode else (settings.hosted_model if settings.model_provider == "openai_compatible" else settings.bedrock_model_id if settings.model_provider == "bedrock" else settings.ollama_model),
        "model_latency_ms": model_latency_ms,
        "mode": "synthetic_demo" if settings.demo_mode else "live",
        "ready": database == "ok" and corpus == "ok" and model in {"ok", "synthetic"},
    }
