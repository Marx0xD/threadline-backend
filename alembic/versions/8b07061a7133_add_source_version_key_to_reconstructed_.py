"""add source version key to reconstructed flow case

Revision ID: 8b07061a7133
Revises: 4a14dcfa2052
Create Date: 2026-07-24 22:30:31.033314

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "8b07061a7133"
down_revision: Union[str, Sequence[str], None] = "4a14dcfa2052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reconstructed_flow_case",
        sa.Column(
            "source_version_key",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "reconstructed_flow_case",
        "source_version_key",
    )
