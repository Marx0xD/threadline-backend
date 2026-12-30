"""add artifact path to indexing identity

Revision ID: a3d9e6f1b742
Revises: 71c4a8e2d9f0
Create Date: 2026-09-04

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a3d9e6f1b742"
down_revision: Union[str, Sequence[str], None] = "71c4a8e2d9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "indexing_job",
        sa.Column("artifact_path", sa.Text(), nullable=True),
    )
    op.add_column(
        "indexed_document",
        sa.Column("artifact_path", sa.Text(), nullable=True),
    )
    op.drop_constraint(
        "uq_indexed_document_artifact",
        "indexed_document",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_indexed_document_artifact",
        "indexed_document",
        ["project_id", "artifact_type", "artifact_id", "artifact_path"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_indexed_document_artifact",
        "indexed_document",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_indexed_document_artifact",
        "indexed_document",
        ["project_id", "artifact_type", "artifact_id"],
    )
    op.drop_column("indexed_document", "artifact_path")
    op.drop_column("indexing_job", "artifact_path")
