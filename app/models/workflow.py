"""ORM models for workflow state tracking.

WorkflowRun is the top-level entity — one row per execution.
StepExecution captures each step's outcome, including retries and audit info.

The split lets us:
  - Show the full history of a workflow run in the API
  - Replay or resume from a specific failed step
  - Surface fine-grained observability (which step is slow? which retries?)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.schemas.workflow import StepStatus, WorkflowStatus


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )


class WorkflowRun(Base):
    """One execution of a workflow definition.

    The `definition` field stores the prompt-chain config used for this run —
    useful for replay and for auditing what version of a workflow produced
    a given output.
    """

    __tablename__ = "workflow_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    workflow_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[WorkflowStatus] = mapped_column(
        SAEnum(WorkflowStatus, name="workflow_status"),
        default=WorkflowStatus.PENDING,
        nullable=False,
        index=True,
    )

    # Input payload submitted by the API caller.
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    # Final aggregated output once all steps complete.
    output_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Workflow definition snapshot — serialized step list and config.
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    steps: Mapped[list[StepExecution]] = relationship(
        "StepExecution",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="StepExecution.sequence",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<WorkflowRun id={self.id} name={self.workflow_name} status={self.status}>"


class StepExecution(Base):
    """Audit record for a single step within a workflow run.

    One row per step *invocation* — if a step retries 3 times we still keep
    one row whose `attempts` count is 3 and whose error_log captures each
    failure. (Could split into one row per attempt if we ever need that.)
    """

    __tablename__ = "step_executions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workflow_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[StepStatus] = mapped_column(
        SAEnum(StepStatus, name="step_status"),
        default=StepStatus.PENDING,
        nullable=False,
    )

    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    input_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    output_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    error_log: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped[WorkflowRun] = relationship("WorkflowRun", back_populates="steps")

    def __repr__(self) -> str:
        return (
            f"<StepExecution name={self.name} seq={self.sequence} "
            f"status={self.status} attempts={self.attempts}>"
        )
