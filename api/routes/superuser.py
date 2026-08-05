import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, EmailStr, Field, field_validator

from api.constants import AUTH_PROVIDER
from api.db import db_client
from api.db.models import UserModel
from api.schemas.user_profile import MAX_NAME_LENGTH
from api.services.auth.depends import get_superuser
from api.services.auth.provisioning import provision_local_user
from api.services.auth.stack_auth import (
    StackAuthSessionError,
    StackAuthUserSearchError,
    stackauth,
)
from api.utils.auth import hash_password
from api.utils.password_policy import PasswordPolicyError, validate_password

router = APIRouter(prefix="/superuser", tags=["superuser"])


class ImpersonateRequest(BaseModel):
    """Request payload for superadmin impersonation.

    ``provider_user_id``, ``user_id``, or ``email`` may be supplied. If more
    than one is provided, ``provider_user_id`` takes precedence, followed by
    ``user_id`` and then ``email``.
    """

    provider_user_id: str | None = None
    user_id: int | None = None
    email: str | None = None


class ImpersonateResponse(BaseModel):
    refresh_token: str
    access_token: str


class SuperuserWorkflowRunResponse(BaseModel):
    id: int
    name: str
    workflow_id: int
    workflow_name: Optional[str]
    user_id: Optional[int]
    organization_id: Optional[int]
    organization_name: Optional[str]
    mode: str
    is_completed: bool
    recording_url: Optional[str]
    transcript_url: Optional[str]
    usage_info: Optional[dict]
    cost_info: Optional[dict]
    initial_context: Optional[dict]
    gathered_context: Optional[dict]
    created_at: datetime


class SuperuserWorkflowRunsListResponse(BaseModel):
    workflow_runs: List[SuperuserWorkflowRunResponse]
    total_count: int
    page: int
    limit: int
    total_pages: int


class SuperuserUserResponse(BaseModel):
    id: int
    email: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    is_superuser: bool
    organization_id: Optional[int]
    # The organization's provider_id, which for local accounts is
    # "org_{mail domain}" — enough for the UI to show which workspace someone is
    # in without a second request. Organizations have no display name column.
    organization_provider_id: Optional[str]
    created_at: datetime
    status: str = Field(default="active", description="User status (e.g., 'active', 'inactive')")


class SuperuserUsersListResponse(BaseModel):
    users: List[SuperuserUserResponse]
    total_count: int
    page: int
    limit: int
    total_pages: int


class CreateUserRequest(BaseModel):
    email: EmailStr
    first_name: str = Field(max_length=MAX_NAME_LENGTH)
    last_name: str = Field(max_length=MAX_NAME_LENGTH)
    password: str
    status: str = Field(default="active", description="User status (e.g., 'active', 'inactive')")

    @field_validator("first_name", "last_name")
    @classmethod
    def not_blank(cls, v: str) -> str:
        collapsed = " ".join(v.split())
        if not collapsed:
            raise ValueError("must not be empty")
        return collapsed

class UpdateUserResponse(BaseModel):
    id: int
    email: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    status: str = Field(default="active", description="User status (e.g., 'active', 'inactive')")

class UpdateUserRequest(BaseModel):
    first_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    last_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    status: Optional[str] = Field(default=None, description="User status (e.g., 'active', 'inactive')")
    password: Optional[str] = Field(default=None, description="New password for the user")
    email: Optional[EmailStr] = Field(default=None, description="New email for the user")

    @field_validator("first_name", "last_name")
    @classmethod
    def not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        collapsed = " ".join(v.split())
        if not collapsed:
            raise ValueError("must not be empty")
        return collapsed


@router.get("/users")
async def list_users(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    limit: int = Query(50, ge=1, le=100, description="Number of items per page"),
    q: Optional[str] = Query(
        None, description="Case-insensitive match on email, first or last name"
    ),
    user: UserModel = Depends(get_superuser),
) -> SuperuserUsersListResponse:
    """Every user in the install. Requires global admin."""
    offset = (page - 1) * limit

    users, total_count = await db_client.list_users_for_superadmin(
        limit=limit, offset=offset, query=q
    )

    total_pages = (total_count + limit - 1) // limit  # Ceiling division

    return SuperuserUsersListResponse(
        users=[SuperuserUserResponse(**row) for row in users],
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )

@router.patch("/users/{user_id}")
async def update_user(
    user_id: int,
    request: UpdateUserRequest,
    user: UserModel = Depends(get_superuser),
) -> UpdateUserResponse:
    """Update a user's profile and/or status. Requires global admin."""
    db_user = await db_client.get_user_by_id(user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    existing_email = db_user.email
    if request.email and request.email != existing_email:
        if await db_client.get_user_by_email(request.email):
            raise HTTPException(status_code=409, detail="User with this email already exists")

    update_data = request.model_dump(exclude_unset=True)

    if "password" in update_data:
        try:
            validate_password(update_data["password"])
            update_data["password_hash"] = hash_password(update_data.pop("password"))
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    updated_user = await db_client.update_user(user_id, update_data)

    return UpdateUserResponse(
        id=updated_user.id,
        email=updated_user.email,
        first_name=updated_user.first_name,
        last_name=updated_user.last_name,
        status=updated_user.status,
    )


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    request: CreateUserRequest,
    user: UserModel = Depends(get_superuser),
) -> SuperuserUserResponse:
    """Create an account and hand the credentials over out of band.

    There is no invite email — the backend cannot send mail — so the admin sets
    the password here and communicates it to the person directly.

    No organization is chosen: the workspace follows from the email's domain
    (organization_provider_id_for_email), so creating someone@yourcompany.com
    puts them alongside everyone else at that domain.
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
        "Global admin {} created account {} in organization {}",
        user.id,
        request.email,
        provisioned.organization.id,
    )

    return SuperuserUserResponse(
        id=provisioned.user.id,
        email=provisioned.user.email,
        first_name=request.first_name,
        last_name=request.last_name,
        # provision_local_user only grants admin when the install has none, which
        # cannot be the case here — the caller is one.
        is_superuser=False,
        organization_id=provisioned.organization.id,
        organization_provider_id=provisioned.organization.provider_id,
        created_at=provisioned.user.created_at,
    )


@router.post("/impersonate")
async def impersonate(
    request: ImpersonateRequest, user: UserModel = Depends(get_superuser)
) -> ImpersonateResponse:
    """Impersonate a user as a super-admin.
    Internally, Stack Auth requires the **provider user ID** (a UUID-ish string)
    to create an impersonation session.
    """

    provider_user_id = (
        request.provider_user_id.strip() if request.provider_user_id else None
    ) or None
    email = request.email.strip().lower() if request.email else None

    # ------------------------------------------------------------------
    # Fallback: resolve provider_user_id from internal ``user_id`` or email.
    # ------------------------------------------------------------------
    if provider_user_id is None:
        if request.user_id is not None:
            db_user = await db_client.get_user_by_id(request.user_id)

            if db_user is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"User with ID {request.user_id} not found.",
                )

            provider_user_id = db_user.provider_id
        elif email:
            db_user = await db_client.get_user_by_email(email)

            if db_user is not None:
                provider_user_id = db_user.provider_id
            else:
                try:
                    stack_users = await stackauth.find_users_by_email(email)
                except StackAuthUserSearchError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="Failed to search Stack Auth users.",
                    ) from exc

                if len(stack_users) == 1 and isinstance(stack_users[0].get("id"), str):
                    provider_user_id = stack_users[0]["id"]
                elif len(stack_users) > 1:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Multiple Stack Auth users matched that email.",
                    )
                else:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"User with email {email} not found.",
                    )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "One of 'provider_user_id', 'user_id', or 'email' must be provided."
                ),
            )

    # ------------------------------------------------------------------
    # Call Stack Auth to create the impersonation session
    # ------------------------------------------------------------------
    try:
        session = await stackauth.impersonate(provider_user_id)
    except StackAuthSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to create Stack Auth impersonation session.",
        ) from exc

    if (
        not isinstance(session, dict)
        or "refresh_token" not in session
        or "access_token" not in session
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to create Stack Auth impersonation session.",
        )

    return ImpersonateResponse(
        refresh_token=session["refresh_token"],
        access_token=session["access_token"],
    )


@router.get("/workflow-runs")
async def get_workflow_runs(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    limit: int = Query(50, ge=1, le=100, description="Number of items per page"),
    filters: Optional[str] = Query(None, description="JSON-encoded filter criteria"),
    sort_by: Optional[str] = Query(
        None, description="Field to sort by (e.g., 'duration', 'created_at')"
    ),
    sort_order: Optional[str] = Query(
        "desc", description="Sort order ('asc' or 'desc')"
    ),
    user: UserModel = Depends(get_superuser),
) -> SuperuserWorkflowRunsListResponse:
    """
    Get paginated list of all workflow runs with organization information.
    Requires superuser privileges.

    Filters should be provided as a JSON-encoded array of filter criteria.
    Example: [{"field": "id", "type": "number", "value": {"value": 680}}]
    """
    offset = (page - 1) * limit

    # Parse filters if provided
    filter_criteria = None
    if filters:
        try:
            filter_criteria = json.loads(filters)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid filter format")

    # Validate sort_order
    if sort_order not in ("asc", "desc"):
        sort_order = "desc"

    workflow_runs, total_count = await db_client.get_workflow_runs_for_superadmin(
        limit=limit,
        offset=offset,
        filters=filter_criteria,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    total_pages = (total_count + limit - 1) // limit  # Ceiling division

    return SuperuserWorkflowRunsListResponse(
        workflow_runs=[SuperuserWorkflowRunResponse(**run) for run in workflow_runs],
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )
