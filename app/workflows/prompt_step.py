"""LLM-driven step implementation.

`PromptStep` is the workhorse — most steps in a workflow will be instances
of this. It takes a prompt template, formats it with the workflow context,
calls the LLM, optionally validates JSON output against a Pydantic schema,
and returns the result.

Schema validation is the production-grade detail: LLMs return malformed JSON
constantly. Catching that at the step boundary (rather than three layers
deep) is what makes the engine retry-able and observable.
"""

from __future__ import annotations

import json
from string import Template
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.exceptions import LLMValidationError
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.workflows.step import Step, StepConfig

_logger = get_logger(__name__)


class PromptStep(Step):
    """A step that runs a prompt through an LLM and returns its output."""

    def __init__(
        self,
        name: str,
        prompt_template: str,
        llm_client: LLMClient,
        *,
        system: str | None = None,
        output_schema: type[BaseModel] | None = None,
        response_format: str = "json",
        config: StepConfig | None = None,
    ):
        self.name = name
        self.prompt_template = prompt_template
        self.llm_client = llm_client
        self.system = system
        self.output_schema = output_schema
        self.response_format = response_format
        self.config = config or StepConfig()

    async def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        prompt = self._render_prompt(context)

        _logger.debug(
            "step.prompt_rendered",
            step=self.name,
            prompt_length=len(prompt),
        )

        response = await self.llm_client.complete(
            prompt,
            system=self.system,
            response_format=self.response_format,
        )

        return self._parse_and_validate(response.content)

    # ------------------------------------------------------------------

    def _render_prompt(self, context: dict[str, Any]) -> str:
        """Substitute $variables in the template from context.

        We use string.Template (not f-strings) so prompts can be loaded
        from external files later without code changes.
        """
        flat = self._flatten_context(context)
        try:
            return Template(self.prompt_template).safe_substitute(flat)
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Failed to render prompt for step {self.name!r}: {exc}") from exc

    @staticmethod
    def _flatten_context(context: dict[str, Any], prefix: str = "") -> dict[str, str]:
        """Flatten nested context into dotted keys for Template substitution.

        Example: {"input": {"text": "hi"}} → {"input.text": "hi"}
        Top-level scalars stay top-level. Dicts get JSON-stringified for
        use as a single placeholder.
        """
        out: dict[str, str] = {}
        for key, value in context.items():
            full_key = f"{prefix}{key}"
            if isinstance(value, dict):
                # Provide both: the JSON blob, and flattened sub-keys.
                out[full_key] = json.dumps(value, ensure_ascii=False)
                out.update(PromptStep._flatten_context(value, prefix=f"{full_key}."))
            else:
                out[full_key] = str(value)
        return out

    def _parse_and_validate(self, raw: str) -> dict[str, Any]:
        """Parse JSON (if expected) and validate against output_schema."""
        if self.response_format == "json":
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise LLMValidationError(
                    schema_name=self.output_schema.__name__ if self.output_schema else "json",
                    errors=[f"Malformed JSON: {exc.msg} (pos {exc.pos})"],
                ) from exc
        else:
            parsed = {"content": raw}

        if self.output_schema is not None:
            try:
                validated = self.output_schema.model_validate(parsed)
                # Return dict form so it can be persisted as JSON.
                return validated.model_dump(mode="json")
            except ValidationError as exc:
                errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
                raise LLMValidationError(
                    schema_name=self.output_schema.__name__,
                    errors=errors,
                ) from exc

        if not isinstance(parsed, dict):
            return {"value": parsed}
        return parsed
