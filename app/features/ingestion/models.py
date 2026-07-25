import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RawRuntimeEvent(Base):
    __tablename__ = "raw_runtime_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    sdk_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sdk_version: Mapped[str] = mapped_column(String(50), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)

    event_kind: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    event_family: Mapped[str] = mapped_column(String(50), nullable=False)
    event_phase: Mapped[str] = mapped_column(String(50), nullable=False)

    service_name: Mapped[str] = mapped_column(String(150), nullable=False)
    environment: Mapped[str] = mapped_column(String(80), nullable=False)
    flow_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parent_flow_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(150), nullable=True)
    operation_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parent_operation_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    span_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parent_span_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)

    transport: Mapped[str | None] = mapped_column(String(50), nullable=True)
    route: Mapped[str | None] = mapped_column(String(500), nullable=True)
    http_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    http_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    http_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    db_system: Mapped[str | None] = mapped_column(String(100), nullable=True)
    db_driver: Mapped[str | None] = mapped_column(String(100), nullable=True)
    db_query_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    db_failed_query_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    db_total_duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    db_slow_query_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    db_unique_fingerprint_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    db_repeated_fingerprint_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    has_error: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_terminal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_custom_user_step: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    error_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    raw_event: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    classified_event: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    indexed_fields: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id"),
        nullable=False,
        index=True,
    )
    ingestion_key_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_ingestion_key.id"),
        nullable=True,
        index=True,
    )
    source_version_key: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("event_id", name="uq_raw_runtime_events_event_id"),
        Index("ix_raw_runtime_events_flow_id", "flow_id"),
        Index("ix_raw_runtime_events_correlation_id", "correlation_id"),
        Index("ix_raw_runtime_events_operation_id", "operation_id"),
        Index("ix_raw_runtime_events_trace_id", "trace_id"),
        Index("ix_raw_runtime_events_event_kind", "event_kind"),
        Index("ix_raw_runtime_events_event_family", "event_family"),
        Index("ix_raw_runtime_events_service_env", "service_name", "environment"),
        Index("ix_raw_runtime_events_route", "route"),
        Index("ix_raw_runtime_events_timestamp", "event_timestamp"),
    )
