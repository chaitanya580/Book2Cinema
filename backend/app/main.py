"""FastAPI application entrypoint: ``uvicorn app.main:app``."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, auth, books, movies
from app.core.config import get_settings
from app.core.logging import configure_logging, log
from app.db.session import init_db

logger = logging.getLogger("b2c.api")


@asynccontextmanager
async def lifespan(_: FastAPI):  # noqa: ANN201
    s = get_settings()
    configure_logging(s.log_level)
    problems = s.validate_production()
    if problems:
        raise RuntimeError("Invalid production configuration: " + "; ".join(problems))
    init_db()
    worker = None
    if s.run_worker_in_api:
        from app.worker import start_background_worker
        worker = start_background_worker()
        log(logger, logging.INFO, "embedded worker started (development convenience)")
    yield
    if worker:
        worker.stop.set()


app = FastAPI(title="Book2Cinema API", version="1.0.0", lifespan=lifespan,
              description="Turn books into cinematic short films. All endpoints except auth, health, "
                          "system status and copyright reports require a Bearer token.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
                   max_age=600)


@app.middleware("http")
async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN201
    started = time.monotonic()
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/media/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.url.path != "/api/health":
        log(logger, logging.INFO, "request", method=request.method, path=request.url.path,
            status=response.status_code, ms=int((time.monotonic() - started) * 1000))
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(x) for x in first.get("loc", [])[1:])
    msg = first.get("msg", "Invalid request").removeprefix("Value error, ")
    return JSONResponse(status_code=422, content={"detail": f"{field}: {msg}" if field else msg})


for r in (auth.router, books.router, movies.router, admin.router):
    app.include_router(r)
