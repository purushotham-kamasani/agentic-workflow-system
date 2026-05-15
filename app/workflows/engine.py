"""Workflow execution engine.

Responsibilities:
  * Run steps in sequence, threading context between them.
  * Persist each step's outcome (input, output, attempts, errors) for audit.
  * Apply per-step retry policy with exponential backoff (via tenacity).
  * Mark the run as completed/failed atomically.

The engine doesn't know what steps do — it just calls `step.execute(context)`.
Adding new step types means writing a new Step subclass, not touching this.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import get_settings
from app.core.exceptions import LLMTransientError, LLMValidationError, StepExecutionError
from app.core.logging import get_logger
from app.models.workflow import StepExecution, WorkflowRun
from app.schemas.workflow import StepStatus, WorkflowStatus
from app.workflows.step import Step

_logger = get_logger(__name__)
_settings = get_settings()


class WorkflowEngine:
    """Executes a sequence of steps for a single WorkflowRun."""

    def __init__(self, session: AsyncSession, steps: list[Step]):
        self.session = session
        self.steps = steps

    async def execute(self, run_id: Any) -> WorkflowRun:
        """Run the workflow associated with `run_id`.

        Loads the run, executes each step, persists results, returns the
        final WorkflowRun row.
        """
        run = await self._load_run(run_id)

        run.status = WorkflowStatus.RUNNING
        run.started_at = datetime.now(UTC)
        await self.session.commit()

        log = _logger.bind(run_id=str(run.id), workflow=run.workflow_name)
        log.info("workflow.started")

        # Workflow-wide context. Step outputs are added keyed by step name.
        context: dict[str, Any] = {"input": run.input_data}

        try:
            for sequence, step in enumerate(self.steps):
                step_record = await self._record_step_start(run.id, step, sequence, context)

                try:
                    output = await self._run_with_retries(step, context, step_record, log)
                except StepExecutionError as exc:
                    await self._record_step_failure(step_record, exc)
                    if step.config.required:
                        await self._fail_run(run, exc)
                        return run
                    # Non-required: keep going with None output.
                    context[step.name] = None
                    continue

                context[step.name] = output
                await self._record_step_success(step_record, output)

            # All steps succeeded — assemble final output.
            run.output_data = {k: v for k, v in context.items() if k != "input"}
            run.status = WorkflowStatus.COMPLETED
            run.completed_at = datetime.now(UTC)
            await self.session.commit()
            log.info("workflow.completed")

        except Exception as exc:
            log.exception("workflow.unexpected_error", error=str(exc))
            await self._fail_run(run, exc)

        return run

    # ------------------------------------------------------------------
    # Step execution with retries
    # ------------------------------------------------------------------

    async def _run_with_retries(
        self,
        step: Step,
        context: dict[str, Any],
        step_record: StepExecution,
        log,
    ) -> dict[str, Any]:
        """Execute a step with exponential-backoff retry.

        Retries on LLMTransientError (network blips, rate limits) and on
        LLMValidationError (bad JSON / schema violations) — both are common
        and often resolve on retry. Other exceptions fail fast.
        """
        attempts = {"n": 0}
        errors: list[str] = []

        async def _attempt() -> dict[str, Any]:
            attempts["n"] += 1
            try:
                return await asyncio.wait_for(
                    step.execute(context),
                    timeout=step.config.timeout_seconds,
                )
            except TimeoutError as exc:
                msg = f"Timeout after {step.config.timeout_seconds}s"
                errors.append(msg)
                raise LLMTransientError(msg) from exc
            except LLMValidationError as exc:
                errors.append(f"Validation failed: {exc.errors}")
                raise
            except LLMTransientError as exc:
                errors.append(f"Transient error: {exc}")
                raise

        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(step.config.max_attempts),
                wait=wait_exponential(
                    multiplier=_settings.workflow_retry_backoff_base,
                    min=1,
                    max=30,
                ),
                retry=retry_if_exception_type((LLMTransientError, LLMValidationError)),
                reraise=True,
            ):
                with attempt:
                    if attempts["n"] > 0:
                        # We're retrying — persist that fact.
                        step_record.attempts = attempts["n"]
                        step_record.status = StepStatus.RETRYING
                        step_record.error_log = errors.copy()
                        await self.session.commit()
                        log.warning(
                            "step.retry",
                            step=step.name,
                            attempt=attempts["n"] + 1,
                            errors_so_far=len(errors),
                        )
                    result = await _attempt()
                    step_record.attempts = attempts["n"]
                    return result
        except RetryError as exc:
            raise StepExecutionError(
                step_name=step.name,
                reason=f"Failed after {attempts['n']} attempts: {errors[-1] if errors else 'unknown'}",
                original_error=exc,
            ) from exc
        except Exception as exc:  # non-retryable
            raise StepExecutionError(
                step_name=step.name,
                reason=f"Non-retryable error: {exc}",
                original_error=exc,
            ) from exc

        # Unreachable, but mypy doesn't know that.
        raise StepExecutionError(step.name, "retry loop exited without result")

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    async def _load_run(self, run_id: Any) -> WorkflowRun:
        result = await self.session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
        run = result.scalar_one()
        return run

    async def _record_step_start(
        self,
        run_id: Any,
        step: Step,
        sequence: int,
        context: dict[str, Any],
    ) -> StepExecution:
        step_record = StepExecution(
            run_id=run_id,
            sequence=sequence,
            name=step.name,
            status=StepStatus.RUNNING,
            attempts=1,
            input_data={"context_keys": list(context.keys())},
            started_at=datetime.now(UTC),
        )
        self.session.add(step_record)
        await self.session.commit()
        await self.session.refresh(step_record)
        return step_record

    async def _record_step_success(
        self,
        step_record: StepExecution,
        output: dict[str, Any],
    ) -> None:
        step_record.status = StepStatus.SUCCESS
        step_record.output_data = output
        step_record.completed_at = datetime.now(UTC)
        await self.session.commit()

    async def _record_step_failure(
        self,
        step_record: StepExecution,
        exc: StepExecutionError,
    ) -> None:
        step_record.status = StepStatus.FAILED
        step_record.error_log = [str(exc)]
        step_record.completed_at = datetime.now(UTC)
        await self.session.commit()

    async def _fail_run(self, run: WorkflowRun, exc: Exception) -> None:
        run.status = WorkflowStatus.FAILED
        run.error_message = str(exc)
        run.completed_at = datetime.now(UTC)
        await self.session.commit()
