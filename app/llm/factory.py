"""LLM client factory.

Single place that decides which concrete client to instantiate based on
config. Importing other concrete clients (openai, anthropic) goes here.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.llm.mock import MockLLMClient

_logger = get_logger(__name__)


def build_llm_client() -> LLMClient:
    """Instantiate the configured LLM client.

    Note: This is wired through FastAPI's dependency injection (see
    `app.api.deps`) so it can be overridden in tests cleanly.
    """
    settings = get_settings()

    if settings.llm_provider == "mock":
        _logger.info("llm_client.init", provider="mock", model=settings.llm_model)
        return MockLLMClient(model=settings.llm_model)

    # Real providers would go here — kept commented so the structure is clear
    # but the project ships with zero external SDK dependencies.
    #
    # if settings.llm_provider == "openai":
    #     from app.llm.openai_client import OpenAIClient
    #     return OpenAIClient(model=settings.llm_model)
    #
    # if settings.llm_provider == "anthropic":
    #     from app.llm.anthropic_client import AnthropicClient
    #     return AnthropicClient(model=settings.llm_model)

    raise ValueError(
        f"Unsupported LLM provider: {settings.llm_provider!r}. "
        "Implement the client in app/llm/<provider>.py and register it here."
    )
