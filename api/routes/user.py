from datetime import datetime, timedelta
from typing import List, Literal, Optional, TypedDict, Union

from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, EmailStr, Field, ValidationError, field_validator

from api.constants import AUTH_PROVIDER
from api.db import db_client
from api.db.models import (
    UserModel,
)
from api.schemas.onboarding_state import OnboardingState, OnboardingStateUpdate
from api.schemas.user_profile import (
    MAX_NAME_LENGTH,
    ChangePasswordRequest,
    ProfileResponse,
    ProfileUpdateRequest,
)
from api.schemas.workflow_configurations import (
    WorkflowConfigurationDefaults,
    get_default_workflow_configurations,
)
from api.services.auth.depends import (
    get_user,
    get_user_with_selected_organization,
    require_local_auth,
)
from api.services.auth.provisioning import (
    organization_provider_id_for_email,
    provision_local_user,
)
from api.services.configuration.ai_model_configuration import (
    convert_legacy_ai_model_configuration_to_v2,
    get_resolved_ai_model_configuration,
    update_organization_ai_model_configuration_last_validated_at,
    upsert_organization_ai_model_configuration_v2,
)
from api.services.configuration.check_validity import (
    APIKeyStatusResponse,
    UserConfigurationValidator,
)
from api.services.configuration.defaults import DEFAULT_SERVICE_PROVIDERS
from api.services.configuration.masking import check_for_masked_keys, mask_user_config
from api.services.configuration.merge import merge_user_configurations
from api.services.configuration.registry import REGISTRY, ServiceType
from api.services.mps_service_key_client import mps_service_key_client
from api.services.organization_preferences import (
    get_organization_preferences,
    upsert_organization_preferences,
)
from api.services.user_onboarding import (
    get_onboarding_state,
    update_onboarding_state,
)
from api.utils.auth import hash_password, verify_password
from api.utils.password_policy import PasswordPolicyError, validate_password

router = APIRouter(prefix="/user")


class AuthUserResponse(TypedDict):
    id: int
    is_superuser: bool


class DefaultConfigurationsResponse(BaseModel):
    llm: dict[str, dict]
    tts: dict[str, dict]
    stt: dict[str, dict]
    embeddings: dict[str, dict]
    realtime: dict[str, dict]
    default_providers: dict[str, str]
    workflow_configurations: WorkflowConfigurationDefaults


@router.get("/configurations/defaults")
async def get_default_configurations() -> DefaultConfigurationsResponse:
    configurations = {
        "llm": {
            provider: model_cls.model_json_schema()
            for provider, model_cls in REGISTRY[ServiceType.LLM].items()
        },
        "tts": {
            provider: model_cls.model_json_schema()
            for provider, model_cls in REGISTRY[ServiceType.TTS].items()
        },
        "stt": {
            provider: model_cls.model_json_schema()
            for provider, model_cls in REGISTRY[ServiceType.STT].items()
        },
        "embeddings": {
            provider: model_cls.model_json_schema()
            for provider, model_cls in REGISTRY[ServiceType.EMBEDDINGS].items()
        },
        "realtime": {
            provider: model_cls.model_json_schema()
            for provider, model_cls in REGISTRY[ServiceType.REALTIME].items()
        },
        "default_providers": DEFAULT_SERVICE_PROVIDERS,
        "workflow_configurations": get_default_workflow_configurations(),
    }
    return DefaultConfigurationsResponse(**configurations)


@router.get("/auth/user")
async def get_auth_user(
    user: UserModel = Depends(get_user),
) -> AuthUserResponse:
    return {
        "id": user.id,
        "is_superuser": user.is_superuser,
    }


def _can_change_password(user: UserModel) -> bool:
    """Whether this account owns its own password.

    False under a hosted provider (identity lives there) and false for any
    account with no hash, e.g. one created through Stack Auth.
    """
    return AUTH_PROVIDER == "local" and bool(user.password_hash)


def _profile_response(user: UserModel) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        is_superuser=bool(user.is_superuser),
        auth_provider=AUTH_PROVIDER,
        can_change_password=_can_change_password(user),
    )


@router.get("/profile")
async def get_profile(user: UserModel = Depends(get_user)) -> ProfileResponse:
    """Everything the account menu and the profile page need, in one call.

    Supersedes GET /user/auth/user for UI purposes: that endpoint returns only
    {id, is_superuser}, so the frontend had to fetch identity separately.
    """
    return _profile_response(user)


@router.put("/profile")
async def update_profile(
    request: ProfileUpdateRequest,
    user: UserModel = Depends(get_user),
) -> ProfileResponse:
    """Update the user's own first and last name.

    Email is not updatable here. It is the login identifier and, under a hosted
    provider, is synced from that provider on every request
    (services/auth/depends.py), so a local edit would be silently reverted.
    """
    await db_client.update_user_names(user.id, request.first_name, request.last_name)

    # The ORM instance predates the UPDATE, so reflect the new values rather than
    # re-reading the row.
    user.first_name = request.first_name
    user.last_name = request.last_name
    return _profile_response(user)


@router.post(
    "/password",
    status_code=204,
    dependencies=[Depends(require_local_auth)],
)
async def change_password(
    request: ChangePasswordRequest,
    user: UserModel = Depends(get_user),
) -> None:
    """Change the caller's own password.

    require_local_auth makes this 404 under a hosted provider; the UI should hide
    the section based on can_change_password instead of relying on that.
    """
    if not user.password_hash:
        # Local mode, but this account has no local password — it was created
        # through a provider. Nothing to replace.
        raise HTTPException(
            status_code=400,
            detail="This account does not use a password.",
        )

    try:
        validate_password(request.new_password)
    except PasswordPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Compared against the stored hash rather than trusting the client, which
    # cannot know the current password's hash.
    if verify_password(request.new_password, user.password_hash):
        raise HTTPException(
            status_code=400,
            detail="New password must be different.",
        )

    await db_client.update_user_password_hash(
        user.id, hash_password(request.new_password)
    )
    logger.info("Password changed for user {}", user.id)


# ---------------------------------------------------------------------------
# Organization User Management
#
# The org-facing counterpart of /superuser/users: any member of an organization
# may view, create and edit that organization's users. The /superuser endpoints
# stay as they are — they see every user in the install; these see exactly one
# organization, and never a global admin.
# ---------------------------------------------------------------------------


class OrganizationUserResponse(BaseModel):
    id: int
    email: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    status: str = Field(default="active", description="User status (e.g., 'active', 'inactive')")
    created_at: datetime


class OrganizationUsersListResponse(BaseModel):
    users: List[OrganizationUserResponse]
    total_count: int
    page: int
    limit: int
    total_pages: int


class CreateOrganizationUserRequest(BaseModel):
    email: EmailStr
    first_name: str = Field(max_length=MAX_NAME_LENGTH)
    last_name: str = Field(max_length=MAX_NAME_LENGTH)
    password: str
    status: Literal["active", "inactive"] = "active"

    @field_validator("first_name", "last_name")
    @classmethod
    def not_blank(cls, v: str) -> str:
        collapsed = " ".join(v.split())
        if not collapsed:
            raise ValueError("must not be empty")
        return collapsed


class UpdateOrganizationUserRequest(BaseModel):
    first_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    last_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    status: Optional[Literal["active", "inactive"]] = None
    password: Optional[str] = Field(default=None, description="New password for the user")

    @field_validator("first_name", "last_name")
    @classmethod
    def not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        collapsed = " ".join(v.split())
        if not collapsed:
            raise ValueError("must not be empty")
        return collapsed


def _organization_user_response(db_user: UserModel) -> OrganizationUserResponse:
    return OrganizationUserResponse(
        id=db_user.id,
        email=db_user.email,
        first_name=db_user.first_name,
        last_name=db_user.last_name,
        status=db_user.status,
        created_at=db_user.created_at,
    )


@router.get("/users")
async def list_organization_users(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    limit: int = Query(50, ge=1, le=100, description="Number of items per page"),
    user: UserModel = Depends(get_user_with_selected_organization),
) -> OrganizationUsersListResponse:
    """The caller's organization's users. Global admins are never listed."""
    offset = (page - 1) * limit

    users, total_count = await db_client.list_users_for_organization(
        user.selected_organization_id, limit=limit, offset=offset
    )

    total_pages = (total_count + limit - 1) // limit  # Ceiling division

    return OrganizationUsersListResponse(
        users=[_organization_user_response(row) for row in users],
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_organization_user(
    request: CreateOrganizationUserRequest,
    user: UserModel = Depends(get_user_with_selected_organization),
) -> OrganizationUserResponse:
    """Create an account in the caller's organization.

    Mirrors POST /superuser/users: local auth only, no invite email — the
    caller sets the password and hands the credentials over out of band.
    """
    if AUTH_PROVIDER != "local":
        # A row with a password_hash could never be signed into, because
        # _handle_oss_auth is unreachable under a hosted provider.
        raise HTTPException(
            status_code=400,
            detail=(
                "Accounts are managed by the authentication provider in this "
                "deployment and cannot be created here."
            ),
        )

    # Tenant isolation. The workspace an account lands in follows from the
    # email's mail domain (organization_provider_id_for_email), so accepting an
    # arbitrary domain would let a member of one organization create accounts
    # in another. The domain must resolve to the caller's own organization.
    organization = await db_client.get_organization_by_id(
        user.selected_organization_id
    )
    if (
        organization is None
        or organization.provider_id != organization_provider_id_for_email(request.email)
    ):
        raise HTTPException(
            status_code=400,
            detail="Email domain does not belong to your organization",
        )

    if await db_client.get_user_by_email(request.email):
        raise HTTPException(status_code=409, detail="Email already registered")

    try:
        validate_password(request.password)
    except PasswordPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    provisioned = await provision_local_user(
        email=request.email,
        password_hash=hash_password(request.password),
        first_name=request.first_name,
        last_name=request.last_name,
        status=request.status,
    )

    logger.info(
        "User {} created account {} in organization {}",
        user.id,
        request.email,
        provisioned.organization.id,
    )

    return OrganizationUserResponse(
        id=provisioned.user.id,
        email=provisioned.user.email,
        first_name=request.first_name,
        last_name=request.last_name,
        status=request.status,
        created_at=provisioned.user.created_at,
    )


@router.patch("/users/{user_id}")
async def update_organization_user(
    user_id: int,
    request: UpdateOrganizationUserRequest,
    user: UserModel = Depends(get_user_with_selected_organization),
) -> OrganizationUserResponse:
    """Update the profile, status and/or password of a user in the caller's org."""
    db_user = await db_client.get_user_by_id(user_id)
    is_member = db_user is not None and await db_client.is_user_member_of_organization(
        user_id, user.selected_organization_id
    )
    if db_user is None or not is_member or db_user.is_superuser:
        # One answer for all three cases, so a global admin's account is
        # indistinguishable from a row that does not exist.
        raise HTTPException(status_code=404, detail="User not found")

    update_data = request.model_dump(exclude_unset=True)

    password = update_data.pop("password", None)
    if password:
        try:
            validate_password(password)
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        update_data["password_hash"] = hash_password(password)

    if update_data:
        db_user = await db_client.update_user(user_id, update_data)

    return _organization_user_response(db_user)


class UserConfigurationRequestResponseSchema(BaseModel):
    llm: dict[str, Union[str, float, list[str], None]] | None = None
    tts: dict[str, Union[str, float, list[str], None]] | None = None
    stt: dict[str, Union[str, float, list[str], None]] | None = None
    embeddings: dict[str, Union[str, float, list[str], None]] | None = None
    realtime: dict[str, Union[str, float, list[str], None]] | None = None
    is_realtime: bool | None = None
    test_phone_number: str | None = None
    timezone: str | None = None
    organization_pricing: dict[str, Union[float, str, bool]] | None = None


def _is_validation_cache_stale(
    last_validated_at: datetime | None,
    validity_ttl_seconds: int,
) -> bool:
    if last_validated_at is None:
        return True

    has_timezone = (
        last_validated_at.tzinfo is not None
        and last_validated_at.utcoffset() is not None
    )
    if has_timezone:
        now = datetime.now(last_validated_at.tzinfo)
    else:
        now = datetime.now()
    return last_validated_at < now - timedelta(seconds=validity_ttl_seconds)


@router.get("/configurations/user")
async def get_user_configurations(
    user: UserModel = Depends(get_user),
) -> UserConfigurationRequestResponseSchema:
    resolved_config = await get_resolved_ai_model_configuration(
        organization_id=user.selected_organization_id,
    )
    masked_config = mask_user_config(resolved_config.effective)
    if user.selected_organization_id:
        preferences = await get_organization_preferences(user.selected_organization_id)
        if preferences.test_phone_number is not None:
            masked_config["test_phone_number"] = preferences.test_phone_number
        if preferences.timezone is not None:
            masked_config["timezone"] = preferences.timezone

    # Add organization pricing info if available
    if user.selected_organization_id:
        org = await db_client.get_organization_by_id(user.selected_organization_id)
        if org and org.price_per_second_usd is not None:
            masked_config["organization_pricing"] = {
                "price_per_second_usd": org.price_per_second_usd,
                "currency": "USD",
                "billing_enabled": True,
            }

    return masked_config


@router.put("/configurations/user")
async def update_user_configurations(
    request: UserConfigurationRequestResponseSchema,
    user: UserModel = Depends(get_user),
) -> UserConfigurationRequestResponseSchema:
    existing_config = (
        await get_resolved_ai_model_configuration(
            organization_id=user.selected_organization_id,
        )
    ).effective

    incoming_dict = request.model_dump(exclude_none=True)

    # Remove organization_pricing from incoming dict as it's read-only
    incoming_dict.pop("organization_pricing", None)
    preferences_update = {
        key: incoming_dict.pop(key)
        for key in ("test_phone_number", "timezone")
        if key in incoming_dict
    }

    if incoming_dict:
        if not user.selected_organization_id:
            raise HTTPException(status_code=400, detail="No organization selected")

        # Merge via helper
        try:
            user_configurations = merge_user_configurations(
                existing_config, incoming_dict
            )
        except ValidationError as e:
            raise HTTPException(status_code=422, detail=str(e))

        try:
            check_for_masked_keys(user_configurations)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        try:
            validator = UserConfigurationValidator()
            await validator.validate(
                user_configurations,
                organization_id=user.selected_organization_id,
                created_by=user.provider_id,
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=e.args[0])

        try:
            organization_configuration = convert_legacy_ai_model_configuration_to_v2(
                user_configurations
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

        await upsert_organization_ai_model_configuration_v2(
            user.selected_organization_id,
            organization_configuration,
        )
    else:
        user_configurations = existing_config

    if user.selected_organization_id and preferences_update:
        preferences = await get_organization_preferences(user.selected_organization_id)
        if "test_phone_number" in preferences_update:
            preferences.test_phone_number = preferences_update["test_phone_number"]
        if "timezone" in preferences_update:
            preferences.timezone = preferences_update["timezone"]
        await upsert_organization_preferences(
            user.selected_organization_id,
            preferences,
        )

    # Return masked version of updated config
    masked_config = mask_user_config(user_configurations)
    if user.selected_organization_id:
        preferences = await get_organization_preferences(user.selected_organization_id)
        if preferences.test_phone_number is not None:
            masked_config["test_phone_number"] = preferences.test_phone_number
        if preferences.timezone is not None:
            masked_config["timezone"] = preferences.timezone

    # Add organization pricing info if available
    if user.selected_organization_id:
        org = await db_client.get_organization_by_id(user.selected_organization_id)
        if org and org.price_per_second_usd is not None:
            masked_config["organization_pricing"] = {
                "price_per_second_usd": org.price_per_second_usd,
                "currency": "USD",
                "billing_enabled": True,
            }

    return masked_config


@router.get("/onboarding-state")
async def get_user_onboarding_state(
    user: UserModel = Depends(get_user),
) -> OnboardingState:
    return await get_onboarding_state(user.id)


@router.put("/onboarding-state")
async def update_user_onboarding_state(
    request: OnboardingStateUpdate,
    user: UserModel = Depends(get_user),
) -> OnboardingState:
    return await update_onboarding_state(user.id, request)


@router.get("/configurations/user/validate")
async def validate_user_configurations(
    validity_ttl_seconds: int = Query(default=60, ge=0, le=86400),
    user: UserModel = Depends(get_user),
) -> APIKeyStatusResponse:
    resolved_config = await get_resolved_ai_model_configuration(
        organization_id=user.selected_organization_id,
    )
    configurations = resolved_config.effective

    if _is_validation_cache_stale(
        configurations.last_validated_at,
        validity_ttl_seconds,
    ):
        validator = UserConfigurationValidator()
        try:
            status = await validator.validate(
                configurations,
                organization_id=user.selected_organization_id,
                created_by=user.provider_id,
            )
            if (
                resolved_config.source == "organization_v2"
                and user.selected_organization_id is not None
            ):
                await update_organization_ai_model_configuration_last_validated_at(
                    user.selected_organization_id
                )
            return status
        except ValueError as e:
            raise HTTPException(status_code=422, detail=e.args[0])
    else:
        return {"status": []}


# API Key Management Endpoints
class APIKeyResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    is_active: bool
    created_at: datetime
    last_used_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None


class CreateAPIKeyRequest(BaseModel):
    name: str


class CreateAPIKeyResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    api_key: str  # Only returned when creating a new key
    created_at: datetime


@router.get("/api-keys")
async def get_api_keys(
    include_archived: bool = Query(default=False),
    user: UserModel = Depends(get_user),
) -> List[APIKeyResponse]:
    """Get all API keys for the user's selected organization."""
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")

    api_keys = await db_client.get_api_keys_by_organization(
        user.selected_organization_id, include_archived=include_archived
    )

    return [
        APIKeyResponse(
            id=key.id,
            name=key.name,
            key_prefix=key.key_prefix,
            is_active=key.is_active,
            created_at=key.created_at,
            last_used_at=key.last_used_at,
            archived_at=key.archived_at,
        )
        for key in api_keys
    ]


@router.post("/api-keys")
async def create_api_key(
    request: CreateAPIKeyRequest,
    user: UserModel = Depends(get_user),
) -> CreateAPIKeyResponse:
    """Create a new API key for the user's selected organization."""
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")

    api_key, raw_key = await db_client.create_api_key(
        organization_id=user.selected_organization_id,
        name=request.name,
        created_by=user.id,
    )

    return CreateAPIKeyResponse(
        id=api_key.id,
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        api_key=raw_key,
        created_at=api_key.created_at,
    )


@router.delete("/api-keys/{api_key_id}")
async def archive_api_key(
    api_key_id: int,
    user: UserModel = Depends(get_user),
) -> dict:
    """Archive an API key (soft delete)."""
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")

    # Verify the API key belongs to the user's organization
    api_keys = await db_client.get_api_keys_by_organization(
        user.selected_organization_id, include_archived=True
    )
    if not any(key.id == api_key_id for key in api_keys):
        raise HTTPException(status_code=404, detail="API key not found")

    success = await db_client.archive_api_key(api_key_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to archive API key")

    return {"success": True, "message": "API key archived successfully"}


@router.put("/api-keys/{api_key_id}/reactivate")
async def reactivate_api_key(
    api_key_id: int,
    user: UserModel = Depends(get_user),
) -> dict:
    """Reactivate an archived API key."""
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")

    # Verify the API key belongs to the user's organization
    api_keys = await db_client.get_api_keys_by_organization(
        user.selected_organization_id, include_archived=True
    )
    if not any(key.id == api_key_id for key in api_keys):
        raise HTTPException(status_code=404, detail="API key not found")

    success = await db_client.reactivate_api_key(api_key_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to reactivate API key")

    return {"success": True, "message": "API key reactivated successfully"}


# Voice Configuration Endpoints
TTSProvider = Literal["elevenlabs", "deepgram", "sarvam", "cartesia", "dograh", "rime"]


class VoiceInfo(BaseModel):
    voice_id: str
    name: str
    description: Optional[str] = None
    accent: Optional[str] = None
    gender: Optional[str] = None
    language: Optional[str] = None
    preview_url: Optional[str] = None


class VoiceFacets(BaseModel):
    """Distinct selector values across a provider's full voice catalog."""

    genders: List[str] = []
    accents: List[str] = []
    languages: List[str] = []


class VoicesResponse(BaseModel):
    provider: str
    voices: List[VoiceInfo]
    facets: Optional[VoiceFacets] = None


@router.get("/configurations/voices/{provider}")
async def get_voices(
    provider: TTSProvider,
    model: Optional[str] = None,
    language: Optional[str] = None,
    q: Optional[str] = None,
    gender: Optional[str] = None,
    accent: Optional[str] = None,
    user: UserModel = Depends(get_user),
) -> VoicesResponse:
    """Get available voices for a TTS provider."""
    try:
        result = await mps_service_key_client.get_voices(
            provider=provider,
            model=model,
            language=language,
            q=q,
            gender=gender,
            accent=accent,
            organization_id=user.selected_organization_id,
            created_by=user.provider_id,
        )
        return VoicesResponse(
            provider=result.get("provider", provider),
            voices=[VoiceInfo(**voice) for voice in result.get("voices", [])],
            facets=result.get("facets"),
        )
    except Exception as e:
        logger.error(f"Failed to fetch voices for {provider}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch voices for {provider}",
        )
