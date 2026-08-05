"""Provisioning for local (OSS) user accounts.

A usable local user is not one row. It needs a `users` row, an `organizations`
row, an `organization_users` membership, and `users.selected_organization_id`
set — without the last one `get_user_with_selected_organization` raises for that
account. This module is the single place that knows that sequence, so
POST /api/v1/auth/signup and scripts/create_superadmin.py cannot drift apart.

Anything that creates a local account should call provision_local_user rather
than assembling the rows itself. The one unavoidable exception is alembic
revision c8a3f5b21e74, which hand-rolls the same sequence in SQL because
migrations in this repository do not import application code.
"""

from dataclasses import dataclass

from loguru import logger

from api.db import db_client
from api.db.models import OrganizationModel, UserModel
from api.enums import OrganizationConfigurationKey
from api.services.auth.depends import create_user_configuration_with_mps_key
from api.services.configuration.ai_model_configuration import (
    convert_legacy_ai_model_configuration_to_v2,
)


@dataclass(frozen=True)
class ProvisionedUser:
    user: UserModel
    organization: OrganizationModel
    # True when this account was made a global admin because the install had
    # none. Read this instead of `user.is_superuser`: the flag is set by a raw
    # UPDATE, so the in-memory instance is stale.
    became_first_superuser: bool


def organization_provider_id_for_email(email: str) -> str:
    """The organization a given email address belongs to.

    Membership is keyed on the mail domain: everyone at `dograh.com` shares one
    organization, and that organization is the tenancy boundary — workflows,
    campaigns, tools, telephony configs, API keys, knowledge bases, recordings
    and usage are all scoped to it.

    That has a consequence worth being explicit about: on an install with public
    signup, two unrelated people registering with the same free-mail domain land
    in the same organization and can see each other's data. Installs where that
    matters should run with ENABLE_SIGNUP=false and create accounts deliberately.
    See docs/deployment/authentication.mdx.
    """
    local_part, separator, domain = email.rpartition("@")
    domain = domain.strip().lower()
    if not separator or not domain or not local_part.strip():
        raise ValueError(
            f"cannot derive an organization from {email!r}: "
            "expected a local part and a domain"
        )
    return f"org_{domain}"


async def _create_default_model_configuration(
    user: UserModel,
    organization: OrganizationModel,
    organization_was_created: bool,
) -> None:
    """Best-effort default AI model configuration.

    Deliberately swallows every failure. It makes an outbound HTTP call to MPS
    for a service key, and an install with no reachable MPS must still be able
    to create accounts. Behaviour carried over from the signup route.

    `organization_was_created` gates the organization-level write. Now that
    accounts are grouped by mail domain, the second person to join an existing
    organization would otherwise overwrite that organization's shared
    MODEL_CONFIGURATION_V2 with a freshly issued key. The per-user configuration
    below is user-scoped and always safe to write.
    """
    try:
        mps_config = await create_user_configuration_with_mps_key(
            user.id, organization.id, user.provider_id
        )
        if not mps_config:
            return

        await db_client.update_user_configuration(user.id, mps_config)

        if not organization_was_created:
            logger.debug(
                "Organization {} already existed; leaving its model configuration alone",
                organization.id,
            )
            return

        model_config_v2 = convert_legacy_ai_model_configuration_to_v2(mps_config)
        await db_client.upsert_configuration(
            organization.id,
            OrganizationConfigurationKey.MODEL_CONFIGURATION_V2.value,
            model_config_v2.model_dump(mode="json", exclude_none=True),
        )
    except Exception:
        logger.warning(
            "Failed to create default configuration for OSS user", exc_info=True
        )


def split_display_name(name: str | None) -> tuple[str | None, str | None]:
    """Split a free-text display name into (first_name, last_name).

    Signup collects one `name` field while the profile page has separate ones, so
    something has to bridge them. Splitting on the first run of whitespace is a
    guess — "Ana Maria Silva" becomes ("Ana", "Maria Silva") — but it beats the
    previous behaviour of accepting the value and discarding it, and the user can
    correct it on the profile page. Returns (None, None) for empty input.
    """
    if not name or not name.strip():
        return None, None
    first, _, rest = name.strip().partition(" ")
    return first, rest.strip() or None


async def provision_local_user(
    *,
    email: str,
    password_hash: str,
    first_name: str | None = None,
    last_name: str | None = None,
    status: str = "active",
) -> ProvisionedUser:
    """Create a local user with everything required to sign in and use the app.

    The account joins the organization for its mail domain, creating that
    organization if it is the first account there. So admin@acme.com and
    hr@acme.com share a workspace, while someone@other.com gets a separate one.
    See organization_provider_id_for_email for the isolation caveat.
    """
    user = await db_client.create_user_with_email(
        email=email,
        password_hash=password_hash,
        first_name=first_name,
        last_name=last_name,
        status=status,
    )

    org_provider_id = organization_provider_id_for_email(email)
    (
        organization,
        organization_was_created,
    ) = await db_client.get_or_create_organization_by_provider_id(
        org_provider_id=org_provider_id, user_id=user.id
    )

    await db_client.add_user_to_organization(user.id, organization.id)
    await db_client.update_user_selected_organization(user.id, organization.id)

    # An install with no global admin has no way to reach Platform Settings or
    # User Management, so the account that creates it first becomes the admin.
    # A no-op once any superuser exists — including the brand admin created by
    # revision c8a3f5b21e74 — so this cannot hand admin to a later signup.
    became_first_superuser = await db_client.promote_user_to_superuser_if_none(user.id)
    if became_first_superuser:
        logger.info("Granted global admin to {} — the install had no superuser", email)

    await _create_default_model_configuration(
        user, organization, organization_was_created
    )

    return ProvisionedUser(
        user=user,
        organization=organization,
        became_first_superuser=became_first_superuser,
    )
