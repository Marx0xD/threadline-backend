from datetime import datetime,timezone

from app.database.base import Base
from sqlalchemy.orm import Mapped, mapped_column
import uuid
from sqlalchemy import (
    ForeignKey,
    String,
    DateTime
)
from sqlalchemy.dialects.postgresql import UUID

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class ThreadlineProject(Base):
    __tablename__ = "threadline_project"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default= uuid.uuid4,
        primary_key=True,
        index=True
    )
    project_name: Mapped[str] =  mapped_column(String,nullable=False)
    project_id: Mapped[str] = mapped_column(String,nullable=False,unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable= False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable= False,
        onupdate=utc_now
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
        String,
        nullable=False,
        default="Default ingestion key",
    )

    key_prefix: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        index=True,
    )

    key_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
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