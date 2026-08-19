import uuid
from datetime import datetime, timezone

from loguru import logger
from pydantic import ValidationError
from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.future import select

from api.db.base_client import BaseDBClient
from api.db.models import (
    OrganizationModel,
    UserConfigurationModel,
    UserModel,
    organization_users_association,
)
from api.enums import UserConfigurationKey
from api.schemas.ai_model_configuration import EffectiveAIModelConfiguration

# Fixed key for the advisory lock that serialises "is there a global admin yet?"
# in promote_user_to_superuser_if_none. Arbitrary but must stay stable, and must
# not collide with another pg_advisory lock key in this codebase.
SUPERUSER_BOOTSTRAP_LOCK_KEY = 4_915_201


class UserClient(BaseDBClient):
    async def get_or_create_user_by_provider_id(
        self, provider_id: str
    ) -> tuple[UserModel, bool]:
        """Return (user, was_created) tuple."""
        async with self.async_session() as session:
            # First try to get existing user
            result = await session.execute(
                select(UserModel).where(UserModel.provider_id == provider_id)
            )
            user = result.scalars().first()

            if user is not None:
                return user, False

            # Use PostgreSQL's INSERT ... ON CONFLICT DO NOTHING
            # This is atomic and handles race conditions at the database level
            stmt = insert(UserModel.__table__).values(
                provider_id=provider_id,
                created_at=datetime.now(timezone.utc),
                selected_organization_id=None,  # Will be set later
                is_superuser=False,  # Default value
            )
            # ON CONFLICT DO NOTHING - if another request already inserted, this becomes a no-op
            stmt = stmt.on_conflict_do_nothing(index_elements=["provider_id"])

            result = await session.execute(stmt)
            await session.commit()
            was_created = result.rowcount > 0

            # Now fetch the user (either the one we just created or the one that existed)
            result = await session.execute(
                select(UserModel).where(UserModel.provider_id == provider_id)
            )
            user = result.scalars().first()

            if user is None:
                # This should never happen, but handle it just in case
                error_msg = (
                    f"Failed to create or fetch user with provider_id {provider_id}"
                )
                raise ValueError(error_msg)
        return user, was_created

    async def get_user_by_id(self, user_id: int) -> UserModel | None:
        """Fetch a user by their internal ID."""
        async with self.async_session() as session:
            result = await session.execute(
                select(UserModel).where(UserModel.id == user_id)
            )
            return result.scalars().first()

    async def _get_user_configuration_row(
        self, session, user_id: int, key: str
    ) -> UserConfigurationModel | None:
        result = await session.execute(
            select(UserConfigurationModel).where(
                UserConfigurationModel.user_id == user_id,
                UserConfigurationModel.key == key,
            )
        )
        return result.scalars().first()

    async def get_user_configuration_value(self, user_id: int, key: str) -> dict | None:
        """Get the JSON value stored for a user under `key`, or None."""
        async with self.async_session() as session:
            row = await self._get_user_configuration_row(session, user_id, key)
            return row.configuration if row else None

    async def upsert_user_configuration_value(
        self, user_id: int, key: str, value: dict
    ) -> dict:
        """Create or update the JSON value stored for a user under `key`."""
        async with self.async_session() as session:
            stmt = insert(UserConfigurationModel.__table__).values(
                user_id=user_id,
                key=key,
                configuration=value,
            )
            stmt = stmt.on_conflict_do_update(
                constraint="_user_configuration_key_uc",
                set_={"configuration": stmt.excluded.configuration},
            ).returning(UserConfigurationModel.configuration)
            try:
                result = await session.execute(stmt)
                await session.commit()
            except Exception as e:
                await session.rollback()
                raise e
            return result.scalar_one()

    async def get_user_configurations(
        self, user_id: int
    ) -> EffectiveAIModelConfiguration:
        async with self.async_session() as session:
            configuration_obj = await self._get_user_configuration_row(
                session, user_id, UserConfigurationKey.MODEL_CONFIGURATION.value
            )
            if not configuration_obj:
                return EffectiveAIModelConfiguration()

            try:
                return EffectiveAIModelConfiguration.model_validate(
                    {
                        **configuration_obj.configuration,
                        "last_validated_at": configuration_obj.last_validated_at,
                    }
                )
            except ValidationError as e:
                # If configuration contains an unsupported provider,
                # return a default configuration without failing
                logger.warning(
                    f"Failed to validate user configuration for user {user_id}: {e}. "
                    "Returning default configuration."
                )
                return EffectiveAIModelConfiguration()

    async def update_user_configuration(
        self, user_id: int, configuration: EffectiveAIModelConfiguration
    ) -> EffectiveAIModelConfiguration:
        value = await self.upsert_user_configuration_value(
            user_id,
            UserConfigurationKey.MODEL_CONFIGURATION.value,
            configuration.model_dump(),
        )
        return EffectiveAIModelConfiguration.model_validate(value)

    async def update_user_configuration_last_validated_at(self, user_id: int) -> None:
        async with self.async_session() as session:
            configuration_obj = await self._get_user_configuration_row(
                session, user_id, UserConfigurationKey.MODEL_CONFIGURATION.value
            )
            if not configuration_obj:
                raise ValueError(f"User configuration with ID {user_id} not found")
            configuration_obj.last_validated_at = datetime.now()
            try:
                await session.commit()
            except Exception as e:
                await session.rollback()
                raise e
            await session.refresh(configuration_obj)

    async def update_user_selected_organization(
        self, user_id: int, organization_id: int
    ) -> None:
        """Update the user's selected organization ID."""
        async with self.async_session() as session:
            from sqlalchemy import update

            # Use a direct UPDATE statement to avoid race conditions
            # This is atomic at the database level
            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(selected_organization_id=organization_id)
            )

            result = await session.execute(stmt)

            if result.rowcount == 0:
                raise ValueError(f"User with ID {user_id} not found")

            await session.commit()

    async def promote_user_to_superuser_if_none(self, user_id: int) -> bool:
        """Make this user a global admin, but only if the install has none yet.

        Returns True when this call performed the promotion.

        The advisory lock is load-bearing. A bare `UPDATE ... WHERE NOT EXISTS
        (SELECT 1 FROM users WHERE is_superuser)` is not enough: under READ
        COMMITTED, two signups racing on a fresh install would both evaluate the
        subquery as "no superuser" — there is no row to lock — and both would be
        promoted. Serialising on a fixed key makes the check-and-set atomic.
        The lock is transaction-scoped, so the commit below releases it.
        """
        async with self.async_session() as session:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": SUPERUSER_BOOTSTRAP_LOCK_KEY},
            )
            result = await session.execute(
                text("""
                    UPDATE users
                    SET is_superuser = true
                    WHERE id = :user_id
                      AND NOT EXISTS (
                          SELECT 1 FROM users WHERE is_superuser IS TRUE
                      )
                """),
                {"user_id": user_id},
            )
            await session.commit()
            return result.rowcount > 0

    async def set_user_superuser(self, user_id: int, is_superuser: bool) -> None:
        """Set the global admin flag unconditionally.

        Unlike promote_user_to_superuser_if_none this is an explicit operator
        action, so it does not care whether other superusers exist.
        """
        async with self.async_session() as session:
            from sqlalchemy import update

            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(is_superuser=is_superuser)
            )
            result = await session.execute(stmt)

            if result.rowcount == 0:
                raise ValueError(f"User with ID {user_id} not found")

            await session.commit()

    async def update_user_email(self, user_id: int, email: str) -> None:
        """Update the user's email address."""
        async with self.async_session() as session:
            from sqlalchemy import update

            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(email=email.lower())
            )
            await session.execute(stmt)
            await session.commit()

    async def get_user_by_email(self, email: str) -> UserModel | None:
        """Fetch a user by their email address (case-insensitive).

        Email addresses are case-insensitive in practice, so a user who
        signed up as "User@example.com" must still be found when they later
        log in as "user@example.com". Compare on lower(email) so lookups are
        robust to capitalization differences across sign-in flows.
        """
        normalized_email = email.lower()
        async with self.async_session() as session:
            result = await session.execute(
                select(UserModel).where(func.lower(UserModel.email) == normalized_email)
            )
            return result.scalars().first()

    async def create_user_with_email(
        self,
        email: str,
        password_hash: str,
        first_name: str | None = None,
        last_name: str | None = None,
        status: str = "active",
    ) -> UserModel:
        """Create a new user with email and password hash.

        Previously took a single `name` argument and silently dropped it, since
        `users` had no name column. It now persists first_name/last_name.
        """
        async with self.async_session() as session:
            user = UserModel(
                provider_id=f"oss_{int(datetime.now(timezone.utc).timestamp())}_{uuid.uuid4()}",
                email=email.lower(),
                password_hash=password_hash,
                first_name=first_name,
                last_name=last_name,
                status=status,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return user

    async def list_users_for_superadmin(
        self,
        limit: int = 50,
        offset: int = 0,
        query: str | None = None,
    ) -> tuple[list[dict], int]:
        """Paginated users with their selected organization, for User Management.

        Returns (rows, total_count). Mirrors get_workflow_runs_for_superadmin:
        count the filtered set first, then fetch one page.

        `query` matches email, first name or last name, case-insensitively.
        """
        from sqlalchemy import or_

        async with self.async_session() as session:
            base = select(UserModel).outerjoin(
                OrganizationModel,
                UserModel.selected_organization_id == OrganizationModel.id,
            )

            if query:
                pattern = f"%{query.strip().lower()}%"
                base = base.where(
                    or_(
                        func.lower(UserModel.email).like(pattern),
                        func.lower(UserModel.first_name).like(pattern),
                        func.lower(UserModel.last_name).like(pattern),
                    )
                )

            total_count = (
                await session.execute(base.with_only_columns(func.count(UserModel.id)))
            ).scalar() or 0

            result = await session.execute(
                base.add_columns(OrganizationModel.provider_id)
                # Newest first, so an account just created through User
                # Management is on the first page.
                .order_by(UserModel.id.desc())
                .limit(limit)
                .offset(offset)
            )

            rows = []
            for user, organization_provider_id in result.all():
                rows.append(
                    {
                        "id": user.id,
                        "email": user.email,
                        "first_name": user.first_name,
                        "last_name": user.last_name,
                        "is_superuser": bool(user.is_superuser),
                        "organization_id": user.selected_organization_id,
                        "organization_provider_id": organization_provider_id,
                        "created_at": user.created_at,
                        "status": user.status,
                    }
                )
            return rows, total_count

    async def list_users_for_organization(
        self,
        organization_id: int,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[UserModel], int]:
        """Paginated members of one organization, for org-level User Management.

        Membership is the organization_users association, not
        selected_organization_id — someone belonging to several workspaces is
        still this organization's user while another one is selected.

        Global admins are excluded unconditionally: the deployment account is
        not an organization user and must be neither listed nor reachable from
        the org-facing screen.
        """
        async with self.async_session() as session:
            base = (
                select(UserModel)
                .join(
                    organization_users_association,
                    organization_users_association.c.user_id == UserModel.id,
                )
                .where(
                    organization_users_association.c.organization_id
                    == organization_id,
                    UserModel.is_superuser.is_(False),
                )
            )

            total_count = (
                await session.execute(base.with_only_columns(func.count(UserModel.id)))
            ).scalar() or 0

            result = await session.execute(
                # Newest first, so an account just created through User
                # Management is on the first page.
                base.order_by(UserModel.id.desc()).limit(limit).offset(offset)
            )
            return list(result.scalars().all()), total_count

    async def update_user_names(
        self, user_id: int, first_name: str | None, last_name: str | None
    ) -> None:
        """Set the user's first and last name."""
        async with self.async_session() as session:
            from sqlalchemy import update

            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(first_name=first_name, last_name=last_name)
            )
            result = await session.execute(stmt)

            if result.rowcount == 0:
                raise ValueError(f"User with ID {user_id} not found")

            await session.commit()

    async def update_user(self, user_id: int, data: dict) -> UserModel:
        """Update arbitrary fields on a user row and return the updated model."""
        from sqlalchemy import update

        async with self.async_session() as session:
            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(**data)
                .returning(UserModel)
            )
            result = await session.execute(stmt)
            updated = result.scalars().first()
            if updated is None:
                raise ValueError(f"User with ID {user_id} not found")
            await session.commit()
            await session.refresh(updated)
            return updated

    async def update_user_password_hash(self, user_id: int, password_hash: str) -> None:
        """Replace the user's stored password hash."""
        async with self.async_session() as session:
            from sqlalchemy import update

            stmt = (
                update(UserModel)
                .where(UserModel.id == user_id)
                .values(password_hash=password_hash)
            )
            result = await session.execute(stmt)

            if result.rowcount == 0:
                raise ValueError(f"User with ID {user_id} not found")

            await session.commit()
