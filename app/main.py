"""FastAPI application entry point.

Run with:
    uvicorn app.main:app --reload
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.exceptions import (
    LLMValidationError,
    StepExecutionError,
    WorkflowNotFoundError,
)
from app.core.logging import configure_logging, get_logger

configure_logging()
_logger = get_logger(__name__)
_settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup / shutdown hook.

    Currently just logs. Real production setups would warm caches, verify
    DB connectivity, etc. here.
    """
    _logger.info(
        "app.startup",
        version=__version__,
        env=_settings.app_env,
        llm_provider=_settings.llm_provider,
    )
    yield
    _logger.info("app.shutdown")


app = FastAPI(
    title="Agentic AI Workflow System",
    description=(
        "Multi-step LLM orchestration platform. Submits workflows that chain "
        "prompt steps with structured-output validation, retry logic, and "
        "full audit history."
    ),
    version=__version__,
    lifespan=lifespan,
    openapi_url=f"{_settings.api_v1_prefix}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS — open for development; lock down in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _settings.is_development else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Exception handlers — map domain exceptions to HTTP responses.
# Keeps API code clean of HTTP details and avoids leaking stack traces.
# ---------------------------------------------------------------------------


@app.exception_handler(WorkflowNotFoundError)
async def _workflow_not_found(_: Request, exc: WorkflowNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(LLMValidationError)
async def _llm_validation(_: Request, exc: LLMValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": "LLM output failed schema validation",
            "schema": exc.schema_name,
            "errors": exc.errors,
        },
    )


@app.exception_handler(StepExecutionError)
async def _step_execution(_: Request, exc: StepExecutionError) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Workflow step failed",
            "step": exc.step_name,
            "reason": exc.reason,
        },
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


app.include_router(api_router, prefix=_settings.api_v1_prefix)


@app.get("/health", tags=["meta"])
async def healthcheck() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "version": __version__}


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {
        "service": "agentic-workflow-system",
        "version": __version__,
        "docs": "/docs",
    }
