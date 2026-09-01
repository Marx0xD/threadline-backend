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
from app.features.indexing_retrieval.enums import ArtifactType


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IndexedDocument(Base):
    __tablename__ = "indexed_document"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "artifact_type",
            "artifact_id",
            name="uq_indexed_document_artifact",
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