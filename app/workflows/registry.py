"""Concrete workflow definitions.

Each workflow is a list of Step objects. New workflows go here as functions
that return their step list, then get registered in `WORKFLOW_REGISTRY`.

The example workflow below ("extract-classify") demonstrates the canonical
4-stage chain mentioned in the project description:
    extract → transform → classify → validate (implicit per step)

Output schemas are co-located with each step for tight coupling between
prompt and expected shape.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.llm.base import LLMClient
from app.workflows.prompt_step import PromptStep
from app.workflows.step import Step, StepConfig

# ---------------------------------------------------------------------------
# Output schemas — Pydantic models the LLM is expected to produce
# ---------------------------------------------------------------------------


class ExtractedEntities(BaseModel):
    """Output of the extraction step."""

    raw_text: str = Field(..., description="Slice of the original input")
    mentions: dict[str, list[str]] = Field(default_factory=dict)


class TransformedRecord(BaseModel):
    """Output of the transform step — normalized structure for downstream use."""

    normalized: bool
    fields: dict[str, Any]


class Classification(BaseModel):
    """Output of the classification step."""

    category: str
    confidence: float = Field(..., ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Workflow builders
# ---------------------------------------------------------------------------


def build_extract_classify_workflow(llm: LLMClient) -> list[Step]:
    """Canonical 3-stage workflow: extract → transform → classify.

    Demonstrates:
      * Prompt chaining (each step references the previous step's output)
      * Per-step output schemas
      * Custom retry/timeout policy per step
    """
    return [
        PromptStep(
            name="extract",
            prompt_template=(
                "Extract structured entities from the following text. "
                "Return ONLY valid JSON matching this shape: "
                '{"raw_text": "...", "mentions": {"people": [...], "dates": [...], "amounts": [...]}}'
                "\n\nText: $input.text"
            ),
            llm_client=llm,
            output_schema=ExtractedEntities,
            config=StepConfig(max_attempts=3, timeout_seconds=30),
        ),
        PromptStep(
            name="transform",
            prompt_template=(
                "Transform the extracted entities into a normalized record. "
                "Return ONLY valid JSON of shape: "
                '{"normalized": true, "fields": {...}}'
                "\n\nExtracted: $extract"
            ),
            llm_client=llm,
            output_schema=TransformedRecord,
            config=StepConfig(max_attempts=2, timeout_seconds=20),
        ),
        PromptStep(
            name="classify",
            prompt_template=(
                "Classify the following content into one of: "
                "[complaint, support_question, praise, general]. "
                "Return ONLY valid JSON: "
                '{"category": "...", "confidence": 0.0-1.0}'
                "\n\nContent: $input.text"
            ),
            llm_client=llm,
            output_schema=Classification,
            config=StepConfig(max_attempts=3, timeout_seconds=15),
        ),
    ]


def build_summarize_workflow(llm: LLMClient) -> list[Step]:
    """Single-step text summarization — used to demonstrate trivial workflows."""
    return [
        PromptStep(
            name="summarize",
            prompt_template="Summarize the following in one sentence.\n\nText: $input.text",
            llm_client=llm,
            response_format="text",
            config=StepConfig(max_attempts=2, timeout_seconds=15),
        ),
    ]


# ---------------------------------------------------------------------------
# Registry — maps workflow name → builder function
# ---------------------------------------------------------------------------


WORKFLOW_REGISTRY: dict[str, Callable[[LLMClient], list[Step]]] = {
    "extract-classify": build_extract_classify_workflow,
    "summarize": build_summarize_workflow,
}


def get_workflow(name: str, llm: LLMClient) -> list[Step]:
    """Return the step list for a named workflow.

    Raises:
        KeyError: workflow not registered.
    """
    if name not in WORKFLOW_REGISTRY:
        raise KeyError(f"Unknown workflow {name!r}. Available: {sorted(WORKFLOW_REGISTRY.keys())}")
    return WORKFLOW_REGISTRY[name](llm)


def list_workflows() -> list[str]:
    """Return all registered workflow names."""
    return sorted(WORKFLOW_REGISTRY.keys())


def serialize_definition(steps: list[Step]) -> dict[str, Any]:
    """Snapshot a workflow definition for persistence.

    Storing the definition with the run lets us reproduce or audit later
    even if the in-code workflow changes.
    """
    return {
        "steps": [
            {
                "name": step.name,
                "schema": step.output_schema.__name__ if step.output_schema else None,
                "config": {
                    "max_attempts": step.config.max_attempts,
                    "timeout_seconds": step.config.timeout_seconds,
                    "required": step.config.required,
                },
            }
            for step in steps
        ]
    }
