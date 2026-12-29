"""`python -m evalforge.api.app` serves the API on port 8020."""

import os
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis import RedisError
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException

from evalforge.api import static
from evalforge.api.deps import Queue
from evalforge.api.routes import (
    configs,
    datasets,
    policies,
    projects,
    proposals,
    reviews,
    runs,
    sessions,
    traces,
)
from evalforge.db import get_engine
from evalforge.errors import EvalForgeError
from evalforge.evaluators.registry import catalogue
from evalforge.logs import configure_logging

log = structlog.get_logger()
MAX_BODY = 10 * 1024 * 1024


def _error(status: int, code: str, message: str, details: list[dict[str, Any]] | None = None) -> JSONResponse:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    body = {"code": code, "message": message, "details": details or [], "request_id": request_id}
    return JSONResponse({"error": body}, status_code=status)


def _length_problem(request: Request) -> JSONResponse | None:
    if "transfer-encoding" in request.headers:
        return _error(411, "length_required", "Send a Content-Length header")
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return _error(413, "too_large", "The request is larger than 10 MB")
    return None


async def _observe(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    request_id = uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    started = time.perf_counter()
    try:
        response = _length_problem(request) or await call_next(request)
    except Exception:
        log.exception("request_failed", method=request.method, path=request.url.path)
        response = _error(
            500, "internal_error", "Something went wrong. Quote the request ID when reporting it."
        )
    response.headers["X-Request-ID"] = request_id
    log.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
    )
    return response


def _on_known(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, EvalForgeError)
    return _error(exc.status, exc.code, exc.message, exc.details)


def _on_validation(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # The rejected value is left out on purpose: it may hold a secret sent to the wrong field.
    skip = ("body", "query", "path", "header")
    details = [
        {"field": ".".join(str(p) for p in e["loc"] if p not in skip), "message": e["msg"]}
        for e in exc.errors()
    ]
    return _error(422, "invalid_input", "The request is not valid", details)


def _on_http(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    codes = {404: "not_found", 405: "method_not_allowed"}
    return _error(exc.status_code, codes.get(exc.status_code, "http_error"), str(exc.detail))


def _on_database(_: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, DataError):
        return _error(422, "invalid_input", "The request contains a value that cannot be stored")
    if isinstance(exc, IntegrityError):
        return _error(409, "conflict", "Another request changed the same data first")
    if isinstance(exc, OperationalError):
        log.error("database_unavailable", exc_info=exc)
        return _error(503, "unavailable", "The database is not available")
    raise exc


def create_app() -> FastAPI:
    catalogue()  # a custom evaluator that cannot be used must stop the start, not the first request
    app = FastAPI(title="EvalForge", version="0.1.0", description="LLM evaluation and release gates")
    app.middleware("http")(_observe)
    app.add_exception_handler(EvalForgeError, _on_known)
    app.add_exception_handler(RequestValidationError, _on_validation)
    app.add_exception_handler(HTTPException, _on_http)
    app.add_exception_handler(SQLAlchemyError, _on_database)
    for module in (sessions, projects, datasets, configs, policies, runs, reviews, traces, proposals):
        app.include_router(module.router)

    app.include_router(static.router)

    @app.get("/health", tags=["health"])
    def health(queue: Queue, response: Response) -> dict[str, Any]:
        state: dict[str, Any] = {"status": "ok", "database": True, "redis": True, "queue_depth": None}
        try:
            with get_engine().connect() as conn:
                conn.execute(text("select 1"))
        except SQLAlchemyError:
            state |= {"status": "unavailable", "database": False}
            response.status_code = 503
        try:
            state["queue_depth"] = queue.depth()
        except RedisError:
            # Runs can still be created; they wait in the database until Redis returns.
            state |= {"redis": False, "status": "degraded" if state["database"] else "unavailable"}
        return state

    return app


def main() -> None:
    configure_logging()
    host = os.environ.get("EVALFORGE_HOST", "127.0.0.1")
    port = int(os.environ.get("EVALFORGE_PORT", "8020"))
    uvicorn.run(create_app(), host=host, port=port, access_log=False)


if __name__ == "__main__":
    main()
