import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.features.indexing_retrieval.enums import ArtifactType, IndexingJobStatus


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IndexedDocument(Base):
    __tablename__ = "indexed_document"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "artifact_type",
            "artifact_id",
            "artifact_path",
            name="uq_indexed_document_artifact",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )

    artifact_type: Mapped[ArtifactType] = mapped_column(
        SQLEnum(
            ArtifactType,
            name="indexed_document_artifact_type",
            native_enum=False,
            values_callable=lambda enum_cls: [
                member.value for member in enum_cls
            ],
        ),
        nullable=False,
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    semantic_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    representation_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    embedding: Mapped[list[float]] = mapped_column(
        Vector(1024),
        nullable=False,
    )

    embedding_provider: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    embedding_model: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    embedding_model_revision: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    source_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "threadline_source_snapshot.id",
            ondelete="CASCADE",
        ),
        nullable=True,
    )

    source_version_key: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    artifact_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    flow_id: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
        index=True,
    )

    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class IndexingJob(Base):
    __tablename__ = "indexing_job"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )
    artifact_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    artifact_type: Mapped[ArtifactType] = mapped_column(
        SQLEnum(
            ArtifactType,
            name="indexing_job_artifact_type",
            native_enum=False,
            values_callable=lambda enum_cls: [
                member.value for member in enum_cls
            ],
        ),
        nullable=False,
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    status: Mapped[IndexingJobStatus] = mapped_column(
        SQLEnum(
            IndexingJobStatus,
            name="indexing_job_status",
            native_enum=False,
            values_callable=lambda enum_cls: [
                member.value for member in enum_cls
            ],
        ),
        default=IndexingJobStatus.PENDING,
        nullable=False,
        index=True,
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
