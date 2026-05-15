"""Workflow service — orchestrates persistence + engine execution.

This is the layer that API routes call. It handles:
  * Validating that the requested workflow exists
  * Creating the WorkflowRun row
  * Returning quickly (the engine runs in the background)
  * Querying run state for status endpoints
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import WorkflowNotFoundError
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.models.workflow import WorkflowRun
from app.schemas.workflow import (
    WorkflowStatus,
    WorkflowSubmitRequest,
)
from app.workflows.engine import WorkflowEngine
from app.workflows.registry import get_workflow, serialize_definition

_logger = get_logger(__name__)


class WorkflowService:
    """Coordinates workflow creation, execution, and querying."""

    def __init__(self, session: AsyncSession, llm: LLMClient):
        self.session = session
        self.llm = llm

    async def submit(self, payload: WorkflowSubmitRequest) -> WorkflowRun:
        """Create a WorkflowRun row and return it (does NOT execute yet).

        The caller is expected to schedule execution via BackgroundTasks.
        Splitting submit() from execute() makes both pieces testable.
        """
        # Resolve workflow now so we fail fast on unknown names.
        steps = get_workflow(payload.workflow_name, self.llm)

        run = WorkflowRun(
            workflow_name=payload.workflow_name,
            status=WorkflowStatus.PENDING,
            input_data=payload.input_data,
            definition=serialize_definition(steps),
        )
        self.session.add(run)
        await self.session.commit()
        await self.session.refresh(run)

        _logger.info(
            "workflow.submitted",
            run_id=str(run.id),
            workflow=payload.workflow_name,
            n_steps=len(steps),
        )
        return run

    async def execute(self, run_id: uuid.UUID) -> WorkflowRun:
        """Run the engine for a previously-submitted workflow.

        Designed to be called from a FastAPI BackgroundTask. The session
        used here MUST be a fresh session (not the request's) because the
        request session closes when the response returns.
        """
        run = await self._get_run_or_raise(run_id)
        steps = get_workflow(run.workflow_name, self.llm)
        engine = WorkflowEngine(self.session, steps)
        return await engine.execute(run_id)

    async def get(self, run_id: uuid.UUID) -> WorkflowRun:
        """Fetch a workflow run with its steps eagerly loaded.

        We expire any cached instance first so the steps relationship reflects
        rows added by an in-flight engine execution on the same session.
        """
        # Drop any cached version so the next query re-reads fresh state.
        cached = await self.session.get(WorkflowRun, run_id)
        if cached is not None:
            await self.session.refresh(cached, attribute_names=["steps"])

        result = await self.session.execute(
            select(WorkflowRun)
            .options(selectinload(WorkflowRun.steps))
            .where(WorkflowRun.id == run_id)
        )
        run = result.scalar_one_or_none()
        if run is None:
            raise WorkflowNotFoundError(f"WorkflowRun {run_id} not found")
        return run

    async def list_runs(self, limit: int = 50, offset: int = 0) -> list[WorkflowRun]:
        """List recent workflow runs, newest first."""
        result = await self.session.execute(
            select(WorkflowRun)
            .options(selectinload(WorkflowRun.steps))
            .order_by(WorkflowRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------------

    async def _get_run_or_raise(self, run_id: uuid.UUID) -> WorkflowRun:
        result = await self.session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
        run = result.scalar_one_or_none()
        if run is None:
            raise WorkflowNotFoundError(f"WorkflowRun {run_id} not found")
        return run
