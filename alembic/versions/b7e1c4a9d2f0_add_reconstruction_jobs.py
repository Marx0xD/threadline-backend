"""add persistent reconstruction jobs

Revision ID: b7e1c4a9d2f0
Revises: 0c977e4de68f
Create Date: 2026-10-30 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7e1c4a9d2f0"
down_revision: str | Sequence[str] | None = "0c977e4de68f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reconstruction_job",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("flow_id", sa.String(length=128), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "requested_revision",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column("processing_revision", sa.Integer(), nullable=True),
        sa.Column(
            "completed_revision",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "revision_attempts",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("claim_token", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "next_dispatch_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_reconstruction_job_status",
        ),
        sa.CheckConstraint(
            "requested_revision >= 1 AND completed_revision >= 0",
            name="ck_reconstruction_job_revisions",
        ),
        sa.CheckConstraint(
            "attempts >= 0 AND revision_attempts >= 0",
            name="ck_reconstruction_job_attempts",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["threadline_project.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "flow_id",
            name="uq_reconstruction_job_project_flow",
        ),
    )
    op.create_index(
        "ix_reconstruction_job_recovery",
        "reconstruction_job",
        ["status", "next_dispatch_at"],
        unique=False,
    )
    op.create_index(
        "ix_reconstruction_job_lease",
        "reconstruction_job",
        ["status", "lease_expires_at"],
        unique=False,
    )
    op.execute(
        """
        INSERT INTO reconstruction_job (
            id,
            project_id,
            flow_id,
            status,
            requested_revision,
            completed_revision,
            attempts,
            revision_attempts,
            available_at,
            next_dispatch_at,
            created_at,
            updated_at
        )
        SELECT
            gen_random_uuid(),
            project_id,
            flow_id,
            'pending',
            1,
            0,
            0,
            0,
            now(),
            now(),
            now(),
            now()
        FROM raw_runtime_events
        WHERE flow_id IS NOT NULL AND flow_id <> ''
        GROUP BY project_id, flow_id
        ON CONFLICT (project_id, flow_id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_reconstruction_job_lease",
        table_name="reconstruction_job",
    )
    op.drop_index(
        "ix_reconstruction_job_recovery",
        table_name="reconstruction_job",
    )
    op.drop_table("reconstruction_job")
