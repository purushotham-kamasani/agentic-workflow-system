"""Pydantic schemas for workflow API contracts.

These are the shapes the API exposes to clients. They are intentionally
separate from the ORM models — schema changes don't have to mean schema
migrations.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WorkflowStatus(str, enum.Enum):
    """Lifecycle states for a workflow run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class StepStatus(str, enum.Enum):
    """Lifecycle states for a single step execution."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    RETRYING = "retrying"
    FAILED = "failed"
    SKIPPED = "skipped"


# ---------- Request schemas ----------


class WorkflowSubmitRequest(BaseModel):
    """Payload submitted by clients to kick off a workflow."""

    workflow_name: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Name of a registered workflow definition.",
        examples=["extract-classify"],
    )
    input_data: dict[str, Any] = Field(
        ...,
        description="Input payload. Shape depends on the chosen workflow.",
        examples=[{"text": "Customer reported a defective product last Tuesday."}],
    )


# ---------- Response schemas ----------


class StepExecutionRead(BaseModel):
    """Read-only step record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sequence: int
    name: str
    status: StepStatus
    attempts: int
    input_data: dict[str, Any] | None
    output_data: dict[str, Any] | None
    error_log: list[str] | None
    started_at: datetime | None
    completed_at: datetime | None


class WorkflowRunRead(BaseModel):
    """Read-only workflow record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_name: str
    status: WorkflowStatus
    input_data: dict[str, Any]
    output_data: dict[str, Any] | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    steps: list[StepExecutionRead] = Field(default_factory=list)


class WorkflowSubmitResponse(BaseModel):
    """Returned immediately when a workflow is submitted.

    The workflow runs in the background; clients poll `GET /workflows/{id}`
    or subscribe via a webhook (future).
    """

    id: uuid.UUID
    status: WorkflowStatus
    workflow_name: str
