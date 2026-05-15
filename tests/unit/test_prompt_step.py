"""Unit tests for PromptStep — rendering, parsing, validation."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from app.core.exceptions import LLMValidationError
from app.llm.mock import MockLLMClient
from app.workflows.prompt_step import PromptStep


class SimpleOutput(BaseModel):
    category: str
    confidence: float = Field(..., ge=0.0, le=1.0)


@pytest.mark.asyncio
async def test_prompt_step_renders_template():
    llm = MockLLMClient(latency_ms=0)
    step = PromptStep(
        name="classify",
        prompt_template="Classify this.\nText: $input.text",
        llm_client=llm,
        output_schema=SimpleOutput,
    )
    result = await step.execute({"input": {"text": "I love this product!"}})
    assert "category" in result
    assert 0.0 <= result["confidence"] <= 1.0


@pytest.mark.asyncio
async def test_prompt_step_validates_schema():
    """Output missing a required field should raise LLMValidationError."""

    class StrictOutput(BaseModel):
        a_field_the_mock_will_never_produce: str

    llm = MockLLMClient(latency_ms=0)
    step = PromptStep(
        name="strict",
        prompt_template="Classify this.\nText: $input.text",
        llm_client=llm,
        output_schema=StrictOutput,
    )
    with pytest.raises(LLMValidationError):
        await step.execute({"input": {"text": "anything"}})


@pytest.mark.asyncio
async def test_prompt_step_flattens_nested_context():
    """Should be able to reference $input.text from nested context."""
    llm = MockLLMClient(latency_ms=0)
    step = PromptStep(
        name="echo",
        prompt_template="Process: $input.text",
        llm_client=llm,
        response_format="text",
    )
    result = await step.execute({"input": {"text": "hello"}})
    assert "content" in result


@pytest.mark.asyncio
async def test_prompt_step_handles_text_response():
    llm = MockLLMClient(latency_ms=0)
    step = PromptStep(
        name="summarize",
        prompt_template="Summarize this. Text: $input.text",
        llm_client=llm,
        response_format="text",
    )
    result = await step.execute({"input": {"text": "A long story. With many sentences."}})
    assert "content" in result
    assert isinstance(result["content"], str)
