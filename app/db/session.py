"""Async SQLAlchemy session setup.

The engine is created once per process; AsyncSessionLocal is a factory.
Sessions are scoped to a request via `get_session` (FastAPI dependency).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

_settings = get_settings()

# echo=True dumps SQL to logs in development — useful for debugging.
engine = create_async_engine(
    _settings.database_url,
    echo=_settings.is_development and not _settings.is_test,
    pool_pre_ping=True,
    future=True,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a database session.

    Commits happen explicitly inside services; this just handles lifecycle
    (close on exit, rollback on exception).
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
