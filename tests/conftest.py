"""Shared pytest fixtures.

Uses an in-memory SQLite database for speed — same SQLAlchemy ORM models,
just a different driver. Each test gets a fresh schema for isolation.

We use StaticPool because in-memory SQLite databases are per-connection;
without it, the background task gets a fresh connection (= fresh empty DB).
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any

# Force test env BEFORE importing app modules.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["LLM_PROVIDER"] = "mock"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.api.deps import get_llm_client, session_for_background
from app.db.session import Base, get_session
from app.llm.mock import MockLLMClient
from app.main import app
from app.services.workflow_service import WorkflowService


@pytest_asyncio.fixture
async def engine():
    """Fresh in-memory SQLite engine per test, with shared connection pool.

    StaticPool keeps a single connection alive for the test's lifetime, so
    background tasks see the same schema (in-memory SQLite is per-connection).
    """
    eng = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        future=True,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def session(session_factory) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as s:
        yield s


@pytest.fixture
def mock_llm() -> MockLLMClient:
    """Deterministic LLM client with no latency for tests."""
    return MockLLMClient(latency_ms=0, seed=42)


@pytest.fixture
def mock_llm_flaky() -> MockLLMClient:
    """Flaky LLM client — useful for testing retry logic."""
    return MockLLMClient(latency_ms=0, flake_rate=0.5, seed=42)


@pytest_asyncio.fixture
async def workflow_service(session, mock_llm) -> WorkflowService:
    return WorkflowService(session=session, llm=mock_llm)


# ---------------------------------------------------------------------------
# FastAPI test client with overridden dependencies.
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def api_client(session_factory, mock_llm) -> AsyncGenerator[AsyncClient, None]:
    """HTTPX async client that hits the FastAPI app in-process."""

    async def _get_session_override():
        async with session_factory() as s:
            yield s

    async def _get_session_for_background_override():
        async with session_factory() as s:
            yield s

    def _get_llm_override():
        return mock_llm

    app.dependency_overrides[get_session] = _get_session_override
    app.dependency_overrides[session_for_background] = _get_session_for_background_override
    app.dependency_overrides[get_llm_client] = _get_llm_override

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Sample payloads.
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_input() -> dict[str, Any]:
    return {
        "text": (
            "Maria Lopez reported a defective product on Monday. "
            "She paid $129.99 last Tuesday and would like a refund."
        )
    }
