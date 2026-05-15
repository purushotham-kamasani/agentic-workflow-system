"""FastAPI dependency providers.

Centralizing dependencies here makes tests trivial — override one provider
to inject fakes/mocks for the whole app.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal, get_session
from app.llm.base import LLMClient
from app.llm.factory import build_llm_client
from app.services.workflow_service import WorkflowService

# Module-level LLM client — built once, reused per request.
# This is safe because LLMClient implementations are async-safe and stateless
# (or at worst hold an httpx.AsyncClient which is itself reusable).
_llm_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    """Return the singleton LLM client."""
    global _llm_client
    if _llm_client is None:
        _llm_client = build_llm_client()
    return _llm_client


async def get_workflow_service(
    session: AsyncSession = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> WorkflowService:
    """Provide a WorkflowService scoped to the current request."""
    return WorkflowService(session=session, llm=llm)


# ---------------------------------------------------------------------------
# Background task helper — needs a fresh session, not the request's.
# ---------------------------------------------------------------------------


async def session_for_background() -> AsyncGenerator[AsyncSession, None]:
    """Yield a session for use in background tasks.

    Background tasks run after the response is returned, by which time the
    request session has closed. This helper creates a new session instead.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
