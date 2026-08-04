import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.features.flow_reconstruction.models import ReconstructedFlowCase
    from app.features.source_intelligence.models import (
        SourceFile,
        SourceRoute,
        SourceSnapshot,
        SourceSymbol,
    )
    from app.features.threadline_project.models import ThreadlineProject


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SourceLink(Base):
    __tablename__ = "threadline_source_link"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, primary_key=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "threadline_project.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    project: Mapped["ThreadlineProject"] = relationship(
        back_populates="source_links",
    )

    reconstructed_flow_case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "reconstructed_flow_case.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    reconstructed_flow_case: Mapped["ReconstructedFlowCase"] = relationship(
        back_populates="source_link",
    )

    source_version_key: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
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
    source_snapshot: Mapped["SourceSnapshot | None"] = relationship(
        back_populates="source_links",
    )

    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    matched_source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "threadline_source_file.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    matched_source_file: Mapped["SourceFile | None"] = relationship(
        back_populates="matched_source_links",
        foreign_keys=[matched_source_file_id],
    )

    matched_source_route_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "threadline_source_route.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    matched_source_route: Mapped["SourceRoute | None"] = relationship(
        back_populates="matched_source_links",
        foreign_keys=[matched_source_route_id],
    )

    matched_source_symbol_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "threadline_source_symbol.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    matched_source_symbol: Mapped["SourceSymbol | None"] = relationship(
        back_populates="matched_source_links",
        foreign_keys=[matched_source_symbol_id],
    )

    start_line: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    end_line: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    runtime_clues: Mapped[dict[str, str | None]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )

    clues_used: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    )

    candidates: Mapped[list[dict[str, str | None]]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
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
    __table_args__ = (
        UniqueConstraint(
            "reconstructed_flow_case_id",
            name="uq_source_link_reconstructed_flow_case",
        ),
        CheckConstraint(
            """
        status IN (
            'missing_key',
            'waiting_snapshot',
            'conflict',
            'insufficient_runtime_clues',
            'no_match',
            'ambiguous',
            'matched'
        )
        """,
            name="ck_source_link_status",
        ),
        CheckConstraint(
            "start_line IS NULL OR start_line > 0",
            name="ck_source_link_start_line_positive",
        ),
        CheckConstraint(
            "end_line IS NULL OR end_line > 0",
            name="ck_source_link_end_line_positive",
        ),
        CheckConstraint(
            """
        start_line IS NULL
        OR end_line IS NULL
        OR end_line >= start_line
        """,
            name="ck_source_link_line_range",
        ),
    )
