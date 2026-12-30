"""One safe error envelope for every failure: code, message, retryable and a reference ID."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError, SQLAlchemyError
from starlette.exceptions import HTTPException

from app.api.errors import AppError

logger = logging.getLogger("app.errors")
CODES = {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 429: "RATE_LIMITED"}


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def error_response(request: Request, status: int, code: str, message: str, *, retryable: bool = False,
                   details: dict | None = None, headers: dict | None = None) -> JSONResponse:
    reference = request_id(request)
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "retryable": retryable, "details": details or {}}, "request_id": reference},
        headers={"X-Request-ID": reference, **(headers or {})},
    )


def _log(event: str, request: Request, exc: Exception, *, trace: bool = False) -> None:
    # Exception text can contain customer content, so only its type is recorded here.
    logger.error(event, extra={"event": event, "request_id": request_id(request), "path": request.url.path, "error_type": type(exc).__name__}, exc_info=exc if trace else None)


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def expected(request: Request, exc: AppError):
        return error_response(request, exc.status_code, exc.code, exc.message, details=exc.details, retryable=exc.status_code == 503)

    @app.exception_handler(HTTPException)
    async def http(request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        return error_response(request, exc.status_code, detail.get("code", CODES.get(exc.status_code, "REQUEST_FAILED")),
                              detail.get("message", str(exc.detail)), retryable=exc.status_code == 429 or "Retry-After" in (exc.headers or {}), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # The submitted value is left out: it may be customer text.
        errors = [{"field": ".".join(str(part) for part in item["loc"][1:]), "problem": item["msg"]} for item in exc.errors()]
        return error_response(request, 422, "VALIDATION_ERROR", "Some of the submitted information is missing or invalid.", details={"errors": errors})

    async def database_unavailable(request: Request, exc: Exception):
        _log("database_unavailable", request, exc)
        return error_response(request, 503, "DATABASE_UNAVAILABLE", "The case database is unavailable or needs an update. Nothing was saved. Ask an operator to run the database migrations, then retry.", retryable=True)

    app.add_exception_handler(OperationalError, database_unavailable)
    app.add_exception_handler(ProgrammingError, database_unavailable)

    @app.exception_handler(IntegrityError)
    async def not_saved(request: Request, exc: IntegrityError):
        _log("case_not_saved", request, exc, trace=True)
        return error_response(request, 500, "CASE_NOT_SAVED", "The result could not be saved, so no case was created or changed. Your message is still here.")

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        _log("database_error", request, exc, trace=True)
        return error_response(request, 503, "DATABASE_ERROR", "The case database could not complete the request. Nothing was saved. Try again.", retryable=True)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        _log("unhandled_request_error", request, exc, trace=True)
        return error_response(request, 500, "INTERNAL_ERROR", "Something went wrong and nothing was saved. Try again, or give the reference to an operator.", retryable=True)
