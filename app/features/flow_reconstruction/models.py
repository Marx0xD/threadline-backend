import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.features.flow_diagnostics.model import FlowDiagnosticReportModel
    from app.features.source_linking.models import SourceLink
    from app.features.threadline_project.models import ThreadlineProject


class ReconstructedFlowCase(Base):
    __tablename__ = "reconstructed_flow_case"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )

    project: Mapped["ThreadlineProject"] = relationship(
        back_populates="reconstructed_flow_cases",
    )

    source_link: Mapped["SourceLink | None"] = relationship(
        back_populates="reconstructed_flow_case",
        uselist=False,
        passive_deletes=True,
    )

    diagnostic_reports: Mapped[list["FlowDiagnosticReportModel"]] = relationship(
        back_populates="reconstructed_flow_case",
        cascade="all, delete-orphan",
    )

    @property
    def public_project_id(self) -> str:
        return self.project.project_id

    flow_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    service_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    source_version_key: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    environment: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    terminal_state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    duration_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    http_method: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
    )

    http_route: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    http_status_code: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    has_error: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )

    error_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    db_query_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    db_duration_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    reconstruction_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="1",
    )

    evidence_event_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    evidence_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    case_file: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )

    # Do not name the Python attribute `metadata`.
    # SQLAlchemy declarative models already reserve that name.
    # The actual database column is still named "metadata".
    case_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "flow_id",
            name="uq_reconstructed_flow_case_project_flow",
        ),
        CheckConstraint(
            "terminal_state IN ('completed', 'failed', 'incomplete', 'unknown')",
            name="ck_reconstructed_flow_case_terminal_state",
        ),
        Index(
            "ix_reconstructed_flow_case_project_id",
            "project_id",
        ),
        Index(
            "ix_reconstructed_flow_case_flow_id",
            "flow_id",
        ),
        Index(
            "ix_reconstructed_flow_case_project_terminal_state",
            "project_id",
            "terminal_state",
        ),
        Index(
            "ix_reconstructed_flow_case_project_has_error",
            "project_id",
            "has_error",
        ),
        Index(
            "ix_reconstructed_flow_case_project_created_at",
            "project_id",
            "created_at",
        ),
    )


class ReconstructionJob(Base):
    __tablename__ = "reconstruction_job"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )
    flow_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    requested_revision: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    processing_revision: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    completed_revision: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    revision_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    claim_token: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_dispatched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    next_dispatch_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "flow_id",
            name="uq_reconstruction_job_project_flow",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_reconstruction_job_status",
        ),
        CheckConstraint(
            "requested_revision >= 1 AND completed_revision >= 0",
            name="ck_reconstruction_job_revisions",
        ),
        CheckConstraint(
            "attempts >= 0 AND revision_attempts >= 0",
            name="ck_reconstruction_job_attempts",
        ),
        Index(
            "ix_reconstruction_job_recovery",
            "status",
            "next_dispatch_at",
        ),
        Index(
            "ix_reconstruction_job_lease",
            "status",
            "lease_expires_at",
        ),
    )
