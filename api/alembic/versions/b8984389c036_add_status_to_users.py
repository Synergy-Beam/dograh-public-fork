"""add status to users

Revision ID: b8984389c036
Revises: e5b8c04d7a19
Create Date: 2026-08-05 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8984389c036"
down_revision: Union[str, None] = "e5b8c04d7a19"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

user_status = sa.Enum("active", "inactive", name="userstatus")


def upgrade() -> None:
    user_status.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "users",
        sa.Column(
            "status",
            user_status,
            nullable=False,
            server_default="active",
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "status")
    user_status.drop(op.get_bind(), checkfirst=True)
