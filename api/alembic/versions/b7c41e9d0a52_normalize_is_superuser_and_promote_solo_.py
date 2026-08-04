"""normalize is_superuser and promote solo user

Revision ID: b7c41e9d0a52
Revises: 00b0201ad918
Create Date: 2026-07-31 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c41e9d0a52"
down_revision: Union[str, None] = "00b0201ad918"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# is_superuser arrived as a plain nullable boolean (revision 9641b4f306cd) with
# no server default, so any row written outside get_or_create_user_by_provider_id
# can hold NULL instead of false. Every read site treats it as a plain boolean
# (`if not user.is_superuser`), so NULL is only ever accidental. Step one
# normalises the column to NOT NULL DEFAULT false.
#
# Step two: nothing in the codebase has ever set is_superuser to true, so an
# install that already has users has no global admin and no supported way to
# obtain one. Promote the single existing user, when — and only when — the table
# holds exactly one row.
#
# The COUNT(*) = 1 guard is deliberate. Promoting the lowest id unconditionally
# would, on a multi-tenant database, hand global admin to whichever account
# happened to sign up first: cross-organization S3 reads (api/routes/
# s3_signed_url.py) and every workflow run in the system. Restricting it to a
# single-row table means this only ever fires on an unambiguous single-tenant
# install, which is the case that actually needs rescuing. Anything larger gets
# an admin through scripts/create_superadmin.py instead.
#
# Both statements are idempotent, and the revision runs as one transaction
# (transaction_per_migration = True, api/alembic/env.py), so a replay or a
# partial failure cannot leave a half-applied state.

_PROMOTE_SOLO_USER_SQL = """
UPDATE users
SET is_superuser = true
WHERE id = (SELECT MIN(id) FROM users)
  AND (SELECT COUNT(*) FROM users) = 1
  AND NOT EXISTS (SELECT 1 FROM users WHERE is_superuser IS TRUE)
"""


def upgrade() -> None:
    op.execute("UPDATE users SET is_superuser = false WHERE is_superuser IS NULL")

    op.alter_column(
        "users",
        "is_superuser",
        existing_type=sa.Boolean(),
        nullable=False,
        server_default=sa.text("false"),
    )

    result = op.get_bind().execute(sa.text(_PROMOTE_SOLO_USER_SQL))
    if result.rowcount:
        print("is_superuser: promoted the single existing user to global admin")
    else:
        print(
            "is_superuser: no promotion (table empty, more than one user, "
            "or a superuser already exists)"
        )


def downgrade() -> None:
    # The promotion is intentionally not reverted: this revision cannot
    # distinguish a user it promoted from one that was already a superuser.
    op.alter_column(
        "users",
        "is_superuser",
        existing_type=sa.Boolean(),
        nullable=True,
        server_default=None,
    )
