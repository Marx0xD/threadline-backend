import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.time import utc_now
from app.database.base import Base

if TYPE_CHECKING:
    from app.features.authentication.model import ThreadlineUser
    from app.features.flow_reconstruction.models import ReconstructedFlowCase
    from app.features.source_intelligence.models import SourceSnapshot, SourceVersion
    from app.features.source_linking.models import SourceLink


class ThreadlineProject(Base):
    __tablename__ = "threadline_project"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
    )

    source_snapshots: Mapped[list["SourceSnapshot"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )

    source_versions: Mapped[list["SourceVersion"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )

    reconstructed_flow_cases: Mapped[list["ReconstructedFlowCase"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )

    source_links: Mapped[list["SourceLink"]] = relationship(
        back_populates="project",
        passive_deletes=True,
    )

    project_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    project_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_user.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    owner: Mapped["ThreadlineUser | None"] = relationship(
        back_populates="projects",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        onupdate=utc_now,
    )


class ThreadlineIngestionKey(Base):
    __tablename__ = "threadline_ingestion_key"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
    )

    project_id_fk: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    key_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        default="Default ingestion key",
    )

    key_prefix: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        index=True,
    )

    key_hash: Mapped[str] = mapped_column(
        String(64),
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

    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "uq_threadline_ingestion_key_key_hash",
            "key_hash",
            unique=True,
        ),
        Index(
            "uq_threadline_ingestion_key_active_project",
            "project_id_fk",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )
