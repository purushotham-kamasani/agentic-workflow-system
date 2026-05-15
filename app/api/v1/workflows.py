"""Workflow API routes.

POST /v1/workflows           — submit a new workflow run
GET  /v1/workflows/{id}      — fetch a run with its steps
GET  /v1/workflows           — list recent runs
GET  /v1/workflows/registry/list — discover available workflow names
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.api.deps import get_llm_client, get_workflow_service, session_for_background
from app.core.exceptions import WorkflowNotFoundError
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.schemas.workflow import (
    WorkflowRunRead,
    WorkflowSubmitRequest,
    WorkflowSubmitResponse,
)
from app.services.workflow_service import WorkflowService
from app.workflows.registry import list_workflows

router = APIRouter(prefix="/workflows", tags=["workflows"])
_logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Background task: execute a workflow in the background.
# Uses a fresh DB session — see app/api/deps.py for the rationale.
# ---------------------------------------------------------------------------


async def _execute_workflow_background(run_id: uuid.UUID, llm: LLMClient) -> None:
    """Run engine for a workflow.

    Errors are swallowed (logged) so we don't crash the background task
    runner — actual error state lives in the DB.

    We resolve `session_for_background` through `app.dependency_overrides`
    when present (tests inject a shared in-memory DB this way), falling
    back to the real implementation otherwise.
    """
    from app.main import app as _app  # local import avoids circular import

    provider = _app.dependency_overrides.get(session_for_background, session_for_background)
    async for session in provider():
        service = WorkflowService(session=session, llm=llm)
        try:
            await service.execute(run_id)
        except Exception:  # pragma: no cover — defensive
            _logger.exception("workflow.background_exec_failed", run_id=str(run_id))


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=WorkflowSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit a new workflow run",
    description=(
        "Creates a workflow run and schedules it for background execution. "
        "Returns immediately with the run ID; poll GET /workflows/{id} for status."
    ),
)
async def submit_workflow(
    payload: WorkflowSubmitRequest,
    background_tasks: BackgroundTasks,
    service: WorkflowService = Depends(get_workflow_service),
    llm: LLMClient = Depends(get_llm_client),
) -> WorkflowSubmitResponse:
    try:
        run = await service.submit(payload)
    except KeyError as exc:
        # Unknown workflow name.
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    background_tasks.add_task(_execute_workflow_background, run.id, llm)

    return WorkflowSubmitResponse(
        id=run.id,
        status=run.status,
        workflow_name=run.workflow_name,
    )


@router.get(
    "/{run_id}",
    response_model=WorkflowRunRead,
    summary="Fetch a workflow run",
)
async def get_workflow_run(
    run_id: uuid.UUID,
    service: WorkflowService = Depends(get_workflow_service),
) -> WorkflowRunRead:
    try:
        run = await service.get(run_id)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return WorkflowRunRead.model_validate(run)


@router.get(
    "",
    response_model=list[WorkflowRunRead],
    summary="List recent workflow runs",
)
async def list_workflow_runs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: WorkflowService = Depends(get_workflow_service),
) -> list[WorkflowRunRead]:
    runs = await service.list_runs(limit=limit, offset=offset)
    return [WorkflowRunRead.model_validate(r) for r in runs]


@router.get(
    "/registry/list",
    response_model=list[str],
    summary="List available workflow names",
    description="Discover which workflows the server knows about.",
)
async def list_workflow_registry() -> list[str]:
    return list_workflows()
