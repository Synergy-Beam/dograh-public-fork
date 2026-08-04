"""rename per-user organizations to the mail-domain scheme

Revision ID: e5b8c04d7a19
Revises: d4e7a2c19f30
Create Date: 2026-07-31 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5b8c04d7a19"
down_revision: Union[str, None] = "d4e7a2c19f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Local accounts used to get one organization each, named org_{user.provider_id}
# where provider_id was "oss_{timestamp}_{uuid4}" (or "oss_superadmin_{brand}"
# for the bootstrap admin). Organizations are now keyed on the account's mail
# domain instead, so everyone at a domain shares one workspace. This renames the
# existing single-member organizations onto the new scheme.
#
# Scope is deliberately narrow. Only organizations whose provider_id matches
# 'org_oss_%' are touched — that prefix is specific to the local provider's old
# naming. Stack Auth organizations are keyed on the Stack team id and are left
# alone.
#
# Collisions are skipped, never merged. If two accounts at the same domain each
# already own an organization, both would want the same new provider_id. Merging
# them would mean moving workflows, campaigns, telephony configs and recordings
# between what are currently separate tenants; that is not something a migration
# should decide. Such organizations keep their old names and are reported below,
# so an operator can consolidate deliberately.

_RENAME_CANDIDATES_SQL = """
SELECT o.id,
       o.provider_id AS old_provider_id,
       'org_' || lower(split_part(u.email, '@', 2)) AS new_provider_id
FROM organizations o
JOIN organization_users ou ON ou.organization_id = o.id
JOIN users u ON u.id = ou.user_id
WHERE o.provider_id LIKE 'org_oss_%'
  AND u.email IS NOT NULL
  AND position('@' in u.email) > 0
GROUP BY o.id, o.provider_id, u.email
HAVING count(*) = 1
   AND (SELECT count(*) FROM organization_users x WHERE x.organization_id = o.id) = 1
ORDER BY o.id
"""


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text(_RENAME_CANDIDATES_SQL)).mappings().all()

    renamed = 0
    skipped: list[str] = []

    for row in rows:
        if row["old_provider_id"] == row["new_provider_id"]:
            continue

        taken = bind.execute(
            sa.text(
                "SELECT id FROM organizations WHERE provider_id = :new_provider_id"
            ),
            {"new_provider_id": row["new_provider_id"]},
        ).scalar()
        if taken is not None:
            skipped.append(
                f"{row['old_provider_id']} -> {row['new_provider_id']} "
                f"(already held by organization {taken})"
            )
            continue

        bind.execute(
            sa.text(
                "UPDATE organizations SET provider_id = :new_provider_id WHERE id = :id"
            ),
            {"new_provider_id": row["new_provider_id"], "id": row["id"]},
        )
        renamed += 1

    print(f"organizations: renamed {renamed} to the mail-domain scheme")
    if skipped:
        print(
            "organizations: skipped the following because the target name is taken. "
            "Consolidate by hand if these should be one workspace:"
        )
        for entry in skipped:
            print(f"  - {entry}")


def downgrade() -> None:
    # Not reversible: the old names embedded a per-user provider_id and a random
    # uuid4 that no longer exists anywhere, so they cannot be reconstructed.
    pass
