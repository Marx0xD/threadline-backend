import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.features.flow_diagnostics.enums import (
    DiagnosticCoverage,
    DiagnosticResult,
    DiagnosticSeverity,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
class FlowDiagnosticReportModel(Base):
    __tablename__ = "flow_diagnostic_report"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    reconstructed_flow_case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reconstructed_flow_case.id", ondelete="CASCADE"),
        nullable=False,
    )

    reconstructed_flow_case = relationship(
        "ReconstructedFlowCase",
        back_populates="diagnostic_reports",
    )
    project_id : Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )
    flow_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    reconstruction_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    diagnostic_ruleset_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    evidence_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    result: Mapped[DiagnosticResult] = mapped_column(
    SQLEnum(
        DiagnosticResult,
        name="diagnostic_result",
        native_enum=False,
        values_callable=lambda enum_cls: [
            member.value for member in enum_cls
        ],
    ),
    nullable=False,
)


    coverage: Mapped[DiagnosticCoverage] = mapped_column(
    SQLEnum(
        DiagnosticCoverage,
        name="diagnostic_coverage",
        native_enum=False,
        values_callable=lambda enum_cls: [
            member.value for member in enum_cls
        ],
    ),
    nullable=False,
    )
    highest_severity: Mapped[DiagnosticSeverity | None] = mapped_column(
    SQLEnum(
        DiagnosticSeverity,
        name="diagnostic_severity",
        native_enum=False,
        values_callable=lambda enum_cls: [
            member.value for member in enum_cls
        ],
    ),
    nullable=True,
)
    finding_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    observation_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    context_gap_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    report_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
    )
    __table_args__ = (
    UniqueConstraint(
        "reconstructed_flow_case_id",
        "reconstruction_version",
        "diagnostic_ruleset_version",
        "evidence_hash",
        name="uq_flow_diagnostic_report_run_identity",
    ),
)
