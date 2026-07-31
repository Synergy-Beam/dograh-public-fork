"""bootstrap brand superadmin from BRAND_ID

Revision ID: c8a3f5b21e74
Revises: b7c41e9d0a52
Create Date: 2026-07-31 10:30:00.000000

"""

import os
import re
from typing import Sequence, Union

import bcrypt
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8a3f5b21e74"
down_revision: Union[str, None] = "b7c41e9d0a52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Creates admin@$BRAND_ID as a global admin, with the organization and
# membership rows a local user needs in order to be usable.
#
# Reads two environment variables:
#   BRAND_ID                    - the mail domain, e.g. "dev.com", "go4rex.com"
#   DOGRAH_SUPERADMIN_PASSWORD  - the password for that account
# and skips itself entirely when either is unset, so installs that do not want
# a bootstrap admin are unaffected.
#
# Three things about this approach are worth knowing before relying on it.
#
# 1. It runs exactly once. Alembic records the revision, so changing BRAND_ID or
#    the password afterwards has no effect and re-running is a no-op. Rotate the
#    password through the application, not by editing the environment.
# 2. Migrations in this repository do not import application code (see the
#    comment in 00b0201ad918). The row sequence below is therefore a frozen copy
#    of POST /api/v1/auth/signup as of this revision, and the min-length check a
#    frozen copy of SignupRequest's validator. Both will drift from the
#    originals; treat auth.py as the source of truth.
# 3. It is skipped unless AUTH_PROVIDER=local. Under Stack Auth, identity lives
#    with the provider, _handle_oss_auth is never reached, and a row with a
#    password_hash could not be logged into.
#
# The steps mirror routes/auth.py:36-56 — users, organizations,
# organization_users, then users.selected_organization_id, without which
# get_user_with_selected_organization fails for this account.
#
# Deliberately not replicated: the "Default API Key" row that
# get_or_create_organization_by_provider_id creates. generate_api_key() discards
# the plaintext (organization_client.py:95 assigns it to `_`), so that row can
# never be matched by _handle_api_key_auth and is decorative. The admin creates a
# real key from /api-keys instead.
#
# Every statement is idempotent, and the revision is one transaction
# (transaction_per_migration = True), so a replay cannot half-apply it.

_ADMIN_LOCAL_PART = "admin"
_MIN_PASSWORD_LENGTH = 8
_BCRYPT_MAX_BYTES = 72

# Mail domain, loosely: labels separated by dots, at least one dot, no "@" or
# whitespace. Kept strict enough to catch a misconfigured value, because
# silently creating "admin@<garbage>" is worse than failing the deploy.
_DOMAIN_RE = re.compile(r"^(?!-)[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def _find_user_id(bind, email: str):
    return bind.execute(
        sa.text("SELECT id FROM users WHERE lower(email) = :email"),
        {"email": email},
    ).scalar()


def upgrade() -> None:
    brand_id = (os.getenv("BRAND_ID") or "").strip().lower()
    password = os.getenv("DOGRAH_SUPERADMIN_PASSWORD") or ""
    auth_provider = (os.getenv("AUTH_PROVIDER") or "local").strip().lower()

    if not brand_id or not password:
        print(
            "brand superadmin: skipped (BRAND_ID and/or "
            "DOGRAH_SUPERADMIN_PASSWORD not set)"
        )
        return

    if auth_provider != "local":
        print(
            f"brand superadmin: skipped (AUTH_PROVIDER={auth_provider!r}; "
            "a password account cannot authenticate under a hosted provider)"
        )
        return

    if not _DOMAIN_RE.match(brand_id):
        raise ValueError(
            f"BRAND_ID={brand_id!r} is not a mail domain. Expected something "
            "like 'dev.com' or 'go4rex.com'."
        )

    if len(password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            "DOGRAH_SUPERADMIN_PASSWORD must be at least "
            f"{_MIN_PASSWORD_LENGTH} characters."
        )

    if len(password.encode("utf-8")) > _BCRYPT_MAX_BYTES:
        raise ValueError(
            "DOGRAH_SUPERADMIN_PASSWORD must be at most "
            f"{_BCRYPT_MAX_BYTES} bytes; bcrypt rejects anything longer."
        )

    email = f"{_ADMIN_LOCAL_PART}@{brand_id}"
    bind = op.get_bind()

    # Already present from an earlier run, a manual insert, or a signup: make
    # sure it is a global admin and leave the password alone.
    existing_id = _find_user_id(bind, email)
    if existing_id is not None:
        bind.execute(
            sa.text("UPDATE users SET is_superuser = true WHERE id = :id"),
            {"id": existing_id},
        )
        print(
            f"brand superadmin: {email} already exists (id={existing_id}); "
            "ensured is_superuser, password untouched"
        )
        return

    # provider_id is deterministic rather than the "oss_{ts}_{uuid4}" form used
    # by create_user_with_email, so a replay collides instead of inserting a
    # duplicate account for the same brand.
    provider_id = f"oss_superadmin_{brand_id}"
    # Organizations are keyed on the account's mail domain (see
    # api/services/auth/provisioning.py::organization_provider_id_for_email), so
    # the admin lands in the same workspace as everyone else at this domain.
    # Revision e5b8c04d7a19 renames organizations created before that rule.
    org_provider_id = f"org_{brand_id}"

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode(
        "utf-8"
    )

    bind.execute(
        sa.text("""
            INSERT INTO users (provider_id, email, password_hash, is_superuser, created_at)
            VALUES (:provider_id, :email, :password_hash, true, now())
            ON CONFLICT (provider_id) DO NOTHING
        """),
        {
            "provider_id": provider_id,
            "email": email,
            "password_hash": password_hash,
        },
    )
    user_id = _find_user_id(bind, email)
    if user_id is None:
        raise RuntimeError(f"failed to create or fetch the user row for {email}")

    bind.execute(
        sa.text("""
            INSERT INTO organizations (provider_id, created_at)
            VALUES (:org_provider_id, now())
            ON CONFLICT (provider_id) DO NOTHING
        """),
        {"org_provider_id": org_provider_id},
    )
    org_id = bind.execute(
        sa.text("SELECT id FROM organizations WHERE provider_id = :org_provider_id"),
        {"org_provider_id": org_provider_id},
    ).scalar()
    if org_id is None:
        raise RuntimeError(
            f"failed to create or fetch the organization row for {org_provider_id}"
        )

    bind.execute(
        sa.text("""
            INSERT INTO organization_users (user_id, organization_id)
            VALUES (:user_id, :org_id)
            ON CONFLICT DO NOTHING
        """),
        {"user_id": user_id, "org_id": org_id},
    )

    bind.execute(
        sa.text("UPDATE users SET selected_organization_id = :org_id WHERE id = :id"),
        {"org_id": org_id, "id": user_id},
    )

    print(
        f"brand superadmin: created {email} (user_id={user_id}, "
        f"organization_id={org_id}) as a global admin"
    )


def downgrade() -> None:
    # Intentionally a no-op. By the time anyone downgrades, this account may own
    # workflows, API keys and runs; deleting it would either cascade into real
    # data or fail on a foreign key. Remove it deliberately instead:
    #   DELETE FROM organization_users WHERE user_id = (
    #       SELECT id FROM users WHERE provider_id = 'oss_superadmin_<BRAND_ID>');
    #   DELETE FROM users WHERE provider_id = 'oss_superadmin_<BRAND_ID>';
    pass
