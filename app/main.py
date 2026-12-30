import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse,Response
from app.api.handlers import error_response, install as install_error_handlers
from app.api.routes.support import router as support_router
from app.api.routes.system import router as system_router
from app.api.routes.system import diagnostics
from app.api.routes.operator import router as operator_router
from app.config import get_settings
from app.middleware import request_id_middleware
from app.observability.logging import configure_logging
from app.observability.middleware import request_logging_middleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from app.db.health import check_schema
from app.db.session import engine

settings = get_settings()
configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Build the immutable retrieval index before accepting requests."""
    try:
        from app.container import get_ai_agent
        get_ai_agent()
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        logger.warning("agent_index_not_ready", extra={"error_type": type(exc).__name__})
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-powered support operations API.",
    lifespan=lifespan,
)
install_error_handlers(app)

@app.middleware("http")
async def authenticate(request: Request, call_next):
    if settings.api_key and request.url.path not in {"/health", "/ready", "/health/live", "/health/ready"}:
        supplied = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(supplied, settings.api_key):
            return error_response(request, 401, "UNAUTHORIZED", "Invalid API key")
    return await call_next(request)
@app.middleware("http")
async def log_requests(request: Request, call_next):
    return await request_logging_middleware(request, call_next)
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    return await request_id_middleware(request, call_next)

app.include_router(
    support_router,
    prefix=settings.api_prefix,
)
app.include_router(system_router, prefix=settings.api_prefix)
app.include_router(operator_router, prefix=settings.api_prefix)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "environment": settings.environment,
    }


@app.get("/health/live", tags=["Health"])
def liveness_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["Health"])
def readiness_check():
    corpus = Path(settings.retrieval_path)
    try:
        check_schema(engine)
        if not corpus.is_file():
            raise FileNotFoundError("retrieval corpus unavailable")
        if not settings.demo_mode and diagnostics()["model"] != "ok":
            raise RuntimeError("model unavailable")
    except Exception:
        logger.exception("readiness_failed")
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def health_readiness_check():
    return readiness_check()

@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
