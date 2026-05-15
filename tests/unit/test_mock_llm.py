"""Unit tests for the mock LLM client."""

from __future__ import annotations

import json

import pytest

from app.core.exceptions import LLMTransientError
from app.llm.mock import MockLLMClient


@pytest.mark.asyncio
async def test_mock_returns_response():
    llm = MockLLMClient(latency_ms=0)
    response = await llm.complete("hello world")
    assert response.content
    assert response.model == "mock-gpt-4o-mini"
    assert response.metadata["simulated"] is True


@pytest.mark.asyncio
async def test_mock_routes_extract_to_json():
    llm = MockLLMClient(latency_ms=0)
    response = await llm.complete(
        "Extract entities from text.\nText: John Smith paid $50 on 2024-01-15",
        response_format="json",
    )
    parsed = json.loads(response.content)
    assert "mentions" in parsed
    assert "John Smith" in parsed["mentions"]["people"]


@pytest.mark.asyncio
async def test_mock_routes_classify_to_json():
    llm = MockLLMClient(latency_ms=0)
    response = await llm.complete(
        "Classify this content.\nText: My product is defective and I want a refund.",
        response_format="json",
    )
    parsed = json.loads(response.content)
    assert parsed["category"] == "complaint"
    assert parsed["confidence"] > 0.5


@pytest.mark.asyncio
async def test_mock_flaky_raises_transient_error():
    """flake_rate=1.0 should always raise."""
    llm = MockLLMClient(latency_ms=0, flake_rate=1.0)
    with pytest.raises(LLMTransientError):
        await llm.complete("anything")


@pytest.mark.asyncio
async def test_mock_deterministic_with_seed():
    """Same seed → same behavior across instances."""
    llm1 = MockLLMClient(latency_ms=0, flake_rate=0.5, seed=42)
    llm2 = MockLLMClient(latency_ms=0, flake_rate=0.5, seed=42)

    results1 = []
    results2 = []
    for _ in range(5):
        try:
            await llm1.complete("test")
            results1.append("ok")
        except LLMTransientError:
            results1.append("flake")
        try:
            await llm2.complete("test")
            results2.append("ok")
        except LLMTransientError:
            results2.append("flake")

    assert results1 == results2
