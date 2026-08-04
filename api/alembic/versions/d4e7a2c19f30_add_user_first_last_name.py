"""add first_name and last_name to users

Revision ID: d4e7a2c19f30
Revises: c8a3f5b21e74
Create Date: 2026-07-31 11:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e7a2c19f30"
down_revision: Union[str, None] = "c8a3f5b21e74"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Nullable rather than NOT NULL DEFAULT '': signup has never collected names, so
# every existing row genuinely has no value and "" would be indistinguishable
# from "not set". The API treats NULL and "" alike as absent; the profile form
# requires both fields only on save.
#
# No backfill from SignupRequest.name — that value was accepted and discarded
# (create_user_with_email ignored it), so there is nothing to recover.


def upgrade() -> None:
    op.add_column("users", sa.Column("first_name", sa.String(), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")
