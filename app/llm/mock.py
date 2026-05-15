"""Mock LLM client — deterministic outputs, no API key needed.

Pattern-matches on the prompt to decide what to "respond" with. Three goals:
  1. Recruiters can `docker compose up` and see the system work end-to-end.
  2. Tests are deterministic and fast (no network, no nondeterminism).
  3. The mock simulates real-world LLM behaviors — occasional malformed JSON,
     occasional refusals — so the validation and retry logic actually exercises.

Inject `seed` to make even the "flaky" failures reproducible in tests.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
from typing import Any

from app.core.exceptions import LLMTransientError
from app.llm.base import LLMClient, LLMResponse


class MockLLMClient(LLMClient):
    """Deterministic LLM client that simulates realistic provider behavior."""

    def __init__(
        self,
        model: str = "mock-gpt-4o-mini",
        *,
        latency_ms: int = 50,
        flake_rate: float = 0.0,
        seed: int | None = None,
    ):
        """
        Args:
            model: model identifier returned in responses
            latency_ms: artificial delay per call (simulates real latency)
            flake_rate: probability (0-1) of raising LLMTransientError;
                        used in integration tests to exercise retry logic
            seed: RNG seed for reproducibility
        """
        self._model = model
        self._latency_s = latency_ms / 1000
        self._flake_rate = flake_rate
        self._rng = random.Random(seed)

    @property
    def model_name(self) -> str:
        return self._model

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        response_format: str = "text",
    ) -> LLMResponse:
        # Simulate network latency.
        await asyncio.sleep(self._latency_s)

        # Occasionally simulate a transient failure so retry paths exercise.
        if self._rng.random() < self._flake_rate:
            raise LLMTransientError("Mock transient error (simulated rate limit)")

        content = self._route(prompt, system or "", response_format)

        return LLMResponse(
            content=content,
            model=self._model,
            metadata={
                "input_tokens": len(prompt) // 4,  # rough approximation
                "output_tokens": len(content) // 4,
                "finish_reason": "stop",
                "simulated": True,
            },
        )

    # ------------------------------------------------------------------
    # Routing — match prompt patterns to plausible responses.
    # Adding a new workflow step just means adding a new case here.
    # ------------------------------------------------------------------

    def _route(self, prompt: str, system: str, response_format: str) -> str:
        # Route by the LEADING task verb only (first ~80 chars). This mirrors
        # how a real instruction-tuned LLM keys on the imperative at the start
        # of the prompt — and avoids false matches when later sections include
        # prior step outputs that happen to contain words like "extracted".
        head = prompt[:80].lower()

        if response_format == "json":
            if head.startswith("extract") or " extract " in head[:40]:
                return self._extract_response(prompt)
            if head.startswith("transform") or " transform " in head[:40]:
                return self._transform_response(prompt)
            if head.startswith("classify") or " classify " in head[:40]:
                return self._classify_response(prompt)
            return json.dumps({"result": "ok", "echo": prompt[:80]})

        if "summari" in head:
            return self._summarize_response(prompt)
        return f"[mock] Acknowledged: {prompt[:120]}"

    # --- step-specific canned responses ---

    def _extract_response(self, prompt: str) -> str:
        """Extract entities — return a JSON object with entity fields."""
        text = self._isolate_input_text(prompt)
        # Naive entity sniffing — just enough to look plausible in demos.
        entities: dict[str, Any] = {
            "raw_text": text[:200],
            "mentions": {
                "people": self._find_capitalized_runs(text)[:3],
                "dates": re.findall(
                    r"\b\d{4}-\d{2}-\d{2}\b|\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b", text
                )[:3],
                "amounts": re.findall(r"\$?\d+(?:,\d{3})*(?:\.\d+)?", text)[:3],
            },
        }
        return json.dumps(entities)

    def _transform_response(self, prompt: str) -> str:
        """Transform — return a normalized record."""
        return json.dumps(
            {
                "normalized": True,
                "fields": {
                    "summary": "Transformed payload (mock)",
                    "tags": ["business", "operational"],
                },
            }
        )

    def _classify_response(self, prompt: str) -> str:
        """Classify — return a category with confidence."""
        text = self._isolate_input_text(prompt).lower()
        if any(k in text for k in ["defective", "broken", "refund", "complaint"]):
            category, confidence = "complaint", 0.92
        elif any(k in text for k in ["question", "how do", "help"]):
            category, confidence = "support_question", 0.88
        elif any(k in text for k in ["thank", "great", "love"]):
            category, confidence = "praise", 0.95
        else:
            category, confidence = "general", 0.61
        return json.dumps({"category": category, "confidence": confidence})

    def _summarize_response(self, prompt: str) -> str:
        text = self._isolate_input_text(prompt)
        first_sentence = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
        return f"Summary: {first_sentence[:200]}"

    # --- helpers ---

    @staticmethod
    def _isolate_input_text(prompt: str) -> str:
        """Pull text after a 'Text:' / 'Input:' marker if present."""
        m = re.search(r"(?:Text|Input|Content):\s*(.+)", prompt, re.DOTALL | re.IGNORECASE)
        return (m.group(1) if m else prompt).strip()

    @staticmethod
    def _find_capitalized_runs(text: str) -> list[str]:
        """Cheap proper-noun heuristic — finds sequences of capitalized words."""
        return re.findall(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b", text)
