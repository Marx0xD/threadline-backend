"""add indexing job

Revision ID: 71c4a8e2d9f0
Revises: dd60f0a7b78a
Create Date: 2026-09-04

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "71c4a8e2d9f0"
down_revision: Union[str, Sequence[str], None] = "dd60f0a7b78a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "indexing_job",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column(
            "artifact_type",
            sa.Enum(
                "source_symbol",
                "source_route",
                "runtime_error",
                "failed_otel_span",
                "database_insight",
                "database_fingerprint_summary",
                "database_query",
                "database_scope",
                "flow_diagnostic",
                "failure_summary",
                "cached_failure_evidence",
                name="indexing_job_artifact_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("artifact_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "completed",
                "failed",
                name="indexing_job_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["threadline_project.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_indexing_job_status"),
        "indexing_job",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_indexing_job_status"), table_name="indexing_job")
    op.drop_table("indexing_job")
