"""align raw runtime events schema

Revision ID: 2c8b81a12007
Revises: 8b07061a7133
Create Date: 2026-07-24 23:23:45.449752

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2c8b81a12007"
down_revision: Union[str, Sequence[str], None] = "8b07061a7133"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "raw_runtime_events",
        sa.Column("project_id", sa.UUID(), nullable=False),
    )
    op.add_column(
        "raw_runtime_events",
        sa.Column("ingestion_key_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "raw_runtime_events",
        sa.Column("source_version_key", sa.UUID(), nullable=True),
    )

    op.create_index(
        "ix_raw_runtime_events_ingestion_key_id",
        "raw_runtime_events",
        ["ingestion_key_id"],
        unique=False,
    )
    op.create_index(
        "ix_raw_runtime_events_project_id",
        "raw_runtime_events",
        ["project_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_raw_runtime_events_project_id",
        "raw_runtime_events",
        "threadline_project",
        ["project_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_raw_runtime_events_ingestion_key_id",
        "raw_runtime_events",
        "threadline_ingestion_key",
        ["ingestion_key_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_raw_runtime_events_ingestion_key_id",
        "raw_runtime_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_raw_runtime_events_project_id",
        "raw_runtime_events",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_raw_runtime_events_project_id",
        table_name="raw_runtime_events",
    )
    op.drop_index(
        "ix_raw_runtime_events_ingestion_key_id",
        table_name="raw_runtime_events",
    )

    op.drop_column("raw_runtime_events", "source_version_key")
    op.drop_column("raw_runtime_events", "ingestion_key_id")
    op.drop_column("raw_runtime_events", "project_id")
