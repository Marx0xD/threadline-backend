"""standardize reconstructed flow case project identity

Revision ID: 98239526921c
Revises: af384d480e7a, 58bc53fcd053
Create Date: 2026-07-20 15:06:19.792734

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "98239526921c"
down_revision: Union[str, Sequence[str], None] = ("af384d480e7a", "58bc53fcd053")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reconstructed_flow_case",
        sa.Column("project_id_uuid", sa.UUID(), nullable=True),
    )
    op.execute(
        """
        UPDATE reconstructed_flow_case AS flow_case
        SET project_id_uuid = project.id
        FROM threadline_project AS project
        WHERE flow_case.project_id = project.project_id
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM reconstructed_flow_case
                WHERE project_id_uuid IS NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot migrate reconstructed_flow_case: unresolved public project identifiers exist';
            END IF;
        END $$;
        """
    )

    op.drop_index(
        "ix_reconstructed_flow_case_project_created_at", "reconstructed_flow_case"
    )
    op.drop_index(
        "ix_reconstructed_flow_case_project_has_error", "reconstructed_flow_case"
    )
    op.drop_index(
        "ix_reconstructed_flow_case_project_terminal_state", "reconstructed_flow_case"
    )
    op.drop_index("ix_reconstructed_flow_case_project_id", "reconstructed_flow_case")
    op.drop_constraint(
        "uq_reconstructed_flow_case_project_flow",
        "reconstructed_flow_case",
        type_="unique",
    )
    op.drop_constraint(
        "reconstructed_flow_case_project_id_fkey",
        "reconstructed_flow_case",
        type_="foreignkey",
    )
    op.drop_column("reconstructed_flow_case", "project_id")
    op.alter_column(
        "reconstructed_flow_case",
        "project_id_uuid",
        new_column_name="project_id",
        existing_type=sa.UUID(),
        nullable=False,
    )
    op.create_foreign_key(
        "fk_reconstructed_flow_case_project_id_threadline_project",
        "reconstructed_flow_case",
        "threadline_project",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_reconstructed_flow_case_project_flow",
        "reconstructed_flow_case",
        ["project_id", "flow_id"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_id",
        "reconstructed_flow_case",
        ["project_id"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_terminal_state",
        "reconstructed_flow_case",
        ["project_id", "terminal_state"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_has_error",
        "reconstructed_flow_case",
        ["project_id", "has_error"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_created_at",
        "reconstructed_flow_case",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.add_column(
        "reconstructed_flow_case",
        sa.Column("project_id_public", sa.String(length=64), nullable=True),
    )
    op.execute(
        """
        UPDATE reconstructed_flow_case AS flow_case
        SET project_id_public = project.project_id
        FROM threadline_project AS project
        WHERE flow_case.project_id = project.id
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM reconstructed_flow_case
                WHERE project_id_public IS NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade reconstructed_flow_case: unresolved UUID project identifiers exist';
            END IF;
        END $$;
        """
    )

    op.drop_index(
        "ix_reconstructed_flow_case_project_created_at", "reconstructed_flow_case"
    )
    op.drop_index(
        "ix_reconstructed_flow_case_project_has_error", "reconstructed_flow_case"
    )
    op.drop_index(
        "ix_reconstructed_flow_case_project_terminal_state", "reconstructed_flow_case"
    )
    op.drop_index("ix_reconstructed_flow_case_project_id", "reconstructed_flow_case")
    op.drop_constraint(
        "uq_reconstructed_flow_case_project_flow",
        "reconstructed_flow_case",
        type_="unique",
    )
    op.drop_constraint(
        "fk_reconstructed_flow_case_project_id_threadline_project",
        "reconstructed_flow_case",
        type_="foreignkey",
    )
    op.drop_column("reconstructed_flow_case", "project_id")
    op.alter_column(
        "reconstructed_flow_case",
        "project_id_public",
        new_column_name="project_id",
        existing_type=sa.String(length=64),
        nullable=False,
    )
    op.create_foreign_key(
        "reconstructed_flow_case_project_id_fkey",
        "reconstructed_flow_case",
        "threadline_project",
        ["project_id"],
        ["project_id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_reconstructed_flow_case_project_flow",
        "reconstructed_flow_case",
        ["project_id", "flow_id"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_id",
        "reconstructed_flow_case",
        ["project_id"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_terminal_state",
        "reconstructed_flow_case",
        ["project_id", "terminal_state"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_has_error",
        "reconstructed_flow_case",
        ["project_id", "has_error"],
    )
    op.create_index(
        "ix_reconstructed_flow_case_project_created_at",
        "reconstructed_flow_case",
        ["project_id", "created_at"],
    )
