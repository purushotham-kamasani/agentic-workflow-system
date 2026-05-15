"""Domain exceptions for the workflow system.

These are caught by FastAPI exception handlers in main.py and mapped to
appropriate HTTP responses. Using custom exceptions keeps business logic
free of HTTP concerns.
"""

from __future__ import annotations


class WorkflowError(Exception):
    """Base exception for all workflow-related errors."""


class WorkflowNotFoundError(WorkflowError):
    """Raised when a workflow run ID can't be found in the database."""


class StepExecutionError(WorkflowError):
    """Raised when a step fails after all retries are exhausted."""

    def __init__(self, step_name: str, reason: str, original_error: Exception | None = None):
        self.step_name = step_name
        self.reason = reason
        self.original_error = original_error
        super().__init__(f"Step '{step_name}' failed: {reason}")


class LLMError(Exception):
    """Base exception for LLM-related errors."""


class LLMTimeoutError(LLMError):
    """Raised when an LLM call exceeds the configured timeout."""


class LLMValidationError(LLMError):
    """Raised when LLM output fails schema validation."""

    def __init__(self, schema_name: str, errors: list[str]):
        self.schema_name = schema_name
        self.errors = errors
        super().__init__(f"LLM output failed validation for {schema_name}: {errors}")


class LLMTransientError(LLMError):
    """Raised for retryable LLM errors (rate limits, transient 5xx, etc.)."""
