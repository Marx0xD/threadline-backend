import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.features.threadline_project.models import ThreadlineProject

if TYPE_CHECKING:
    from app.features.source_linking.models import SourceLink


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SourceSnapshot(Base):
    __tablename__ = "threadline_source_snapshot"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, primary_key=True
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )

    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    head_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_dirty: Mapped[bool] = mapped_column(Boolean, nullable=False)

    project: Mapped["ThreadlineProject"] = relationship(
        back_populates="source_snapshots",
    )
    source_files: Mapped[list["SourceFile"]] = relationship(
        back_populates="source_snapshot",
        cascade="all, delete-orphan",
    )
    source_versions: Mapped[list["SourceVersion"]] = relationship(
        back_populates="source_snapshot",
        cascade="all, delete-orphan",
    )
    source_links: Mapped[list["SourceLink"]] = relationship(
        back_populates="source_snapshot",
        passive_deletes=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "snapshot_hash",
            name="uq_source_snapshot_project_hash",
        ),
    )


class SourceFile(Base):
    __tablename__ = "threadline_source_file"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, primary_key=True
    )
    relative_path: Mapped[str] = mapped_column(String, nullable=False)
    file_hash: Mapped[str] = mapped_column(String, nullable=False)

    language: Mapped[str] = mapped_column(String, nullable=False)

    parse_status: Mapped[str] = mapped_column(String, nullable=False)

    error: Mapped[str | None] = mapped_column(String, nullable=True)

    source_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("threadline_source_snapshot.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_snapshot: Mapped["SourceSnapshot"] = relationship(
        back_populates="source_files"
    )

    source_symbols: Mapped[list["SourceSymbol"]] = relationship(
        back_populates="source_file",
        cascade="all, delete-orphan",
    )

    source_routes: Mapped[list["SourceRoute"]] = relationship(
        back_populates="source_file",
        cascade="all, delete-orphan",
    )
    matched_source_links: Mapped[list["SourceLink"]] = relationship(
        back_populates="matched_source_file",
    )

    __table_args__ = (
        UniqueConstraint(
            "source_snapshot_id",
            "relative_path",
            name="uq_source_file_snapshot_path",
        ),
    )


class SourceSymbol(Base):
    __tablename__ = "threadline_source_symbol"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, primary_key=True
    )

    symbol_type: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    qualified_name: Mapped[str | None] = mapped_column(String, nullable=True)
    start_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("threadline_source_file.id", ondelete="CASCADE"),
        nullable=False,
    )

    source_file: Mapped["SourceFile"] = relationship(back_populates="source_symbols")
    matched_source_links: Mapped[list["SourceLink"]] = relationship(
        back_populates="matched_source_symbol",
    )


class SourceRoute(Base):
    __tablename__ = "threadline_source_route"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
    )

    method: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str] = mapped_column(String, nullable=False)
    handler: Mapped[str | None] = mapped_column(String, nullable=True)

    start_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_line: Mapped[int | None] = mapped_column(Integer, nullable=True)

    source_file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("threadline_source_file.id", ondelete="CASCADE"),
        nullable=False,
    )

    source_file: Mapped["SourceFile"] = relationship(
        back_populates="source_routes",
    )
    matched_source_links: Mapped[list["SourceLink"]] = relationship(
        back_populates="matched_source_route",
    )


class SourceVersion(Base):
    __tablename__ = "threadline_source_version"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, primary_key=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_project.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("threadline_source_snapshot.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_version_key: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    project: Mapped["ThreadlineProject"] = relationship(
        back_populates="source_versions"
    )
    source_snapshot: Mapped["SourceSnapshot"] = relationship(
        back_populates="source_versions",
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source_version_key",
            name="uq_source_version_project_key",
        ),
    )
