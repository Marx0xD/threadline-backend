"""create threadline project tables

Revision ID: c8e372186ab0
Revises: eb5caeab273e
Create Date: 2026-06-22 22:41:08.298558

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8e372186ab0"
down_revision: Union[str, Sequence[str], None] = "eb5caeab273e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_table(
        "threadline_project",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("project_name", sa.String(length=150), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_threadline_project"),
        sa.UniqueConstraint("project_id", name="uq_threadline_project_project_id"),
    )

    op.create_table(
        "threadline_ingestion_key",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("project_id_fk", sa.UUID(), nullable=False),
        sa.Column("key_name", sa.String(length=150), nullable=False),
        sa.Column("key_prefix", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id_fk"],
            ["threadline_project.id"],
            name="fk_threadline_ingestion_key_project_id_fk",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_threadline_ingestion_key"),
    )

    op.create_index(
        "ix_threadline_ingestion_key_project_id_fk",
        "threadline_ingestion_key",
        ["project_id_fk"],
        unique=False,
    )

    op.create_index(
        "ix_threadline_ingestion_key_key_prefix",
        "threadline_ingestion_key",
        ["key_prefix"],
        unique=False,
    )

    op.create_index(
        "uq_threadline_ingestion_key_key_hash",
        "threadline_ingestion_key",
        ["key_hash"],
        unique=True,
    )

    op.create_index(
        "uq_threadline_ingestion_key_active_project",
        "threadline_ingestion_key",
        ["project_id_fk"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_index(
        "uq_threadline_ingestion_key_active_project",
        table_name="threadline_ingestion_key",
    )

    op.drop_index(
        "uq_threadline_ingestion_key_key_hash",
        table_name="threadline_ingestion_key",
    )

    op.drop_index(
        "ix_threadline_ingestion_key_key_prefix",
        table_name="threadline_ingestion_key",
    )

    op.drop_index(
        "ix_threadline_ingestion_key_project_id_fk",
        table_name="threadline_ingestion_key",
    )

    op.drop_table("threadline_ingestion_key")
    op.drop_table("threadline_project")
