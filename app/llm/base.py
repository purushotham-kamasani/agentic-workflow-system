"""LLM client abstraction.

`LLMClient` is the interface every provider implements. The rest of the app
talks only to this interface — adding OpenAI or Anthropic later means writing
one new file and changing one env var.

This is small but does a lot of work in interviews: it's the canonical
"explain why this design" pattern (dependency inversion, ports & adapters,
testability via the mock client).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response shape across providers."""

    content: str
    model: str
    # Provider-specific metadata (token counts, finish reason, etc.).
    metadata: dict[str, Any]


class LLMClient(ABC):
    """Async interface every concrete LLM provider implements."""

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        response_format: str = "text",  # "text" or "json"
    ) -> LLMResponse:
        """Run a single completion. Should raise LLMError on failure."""
        raise NotImplementedError

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Human-readable model identifier (for audit logs)."""
        raise NotImplementedError
