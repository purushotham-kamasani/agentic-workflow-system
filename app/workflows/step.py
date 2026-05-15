"""Step abstractions for the workflow engine.

A `Step` is one unit of work in a chain. Each step:
  - takes a context dict as input
  - returns a partial context dict to merge into the workflow state
  - declares its own validation schema and retry policy

The orchestrator (workflows/engine.py) runs steps in sequence, persists
each step's outcome, and handles retries and short-circuiting on failure.

Splitting "what a step does" (this file) from "how steps are run" (engine.py)
makes both pieces testable in isolation.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


@dataclass(frozen=True)
class StepConfig:
    """Per-step configuration knobs.

    Defaults are conservative; individual steps can tighten or loosen them.
    """

    max_attempts: int = 3
    timeout_seconds: int = 30
    # If True, a failure here marks the whole workflow as failed.
    # If False, the workflow continues with this step's output set to None.
    required: bool = True


@dataclass
class StepResult:
    """Outcome of one step execution."""

    output: dict[str, Any]
    attempts_used: int
    errors: list[str] = field(default_factory=list)


class Step(abc.ABC):
    """Abstract base for a workflow step.

    Subclasses implement `execute()`. Optionally override `output_schema`
    to validate LLM outputs against a Pydantic model.
    """

    #: Step name — used in logs, audit records, and routing.
    name: str = "unnamed-step"

    #: Pydantic model for output validation. None = no validation.
    output_schema: type[BaseModel] | None = None

    #: Retry / timeout policy.
    config: StepConfig = StepConfig()

    @abc.abstractmethod
    async def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        """Run the step.

        Args:
            context: accumulated workflow state. Includes the original
                     `input_data` plus every prior step's output keyed by
                     step name.

        Returns:
            A dict to merge into the workflow context under this step's name.
            Will be validated against `output_schema` if defined.

        Raises:
            LLMError or any exception — engine handles retries and logging.
        """
        raise NotImplementedError
