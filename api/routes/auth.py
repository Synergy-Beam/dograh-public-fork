from fastapi import APIRouter, Depends, HTTPException

from api.constants import ENABLE_SIGNUP
from api.db import db_client
from api.db.models import UserModel
from api.enums import PostHogEvent
from api.schemas.auth import (
    AuthResponse,
    LoginRequest,
    PasswordPolicyResponse,
    PasswordPolicyRule,
    SignupRequest,
    UserResponse,
)
from api.services.auth.depends import get_user, require_local_auth
from api.services.auth.provisioning import provision_local_user, split_display_name
from api.services.posthog_client import capture_event
from api.utils.auth import create_jwt_token, hash_password, verify_password
from api.utils.password_policy import describe_rules

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)


@router.post(
    "/signup",
    response_model=AuthResponse,
    dependencies=[Depends(require_local_auth)],
)
async def signup(request: SignupRequest):
    if not ENABLE_SIGNUP:
        raise HTTPException(status_code=403, detail="Signup is disabled")

    # Check if email is already taken
    existing_user = await db_client.get_user_by_email(request.email)
    if existing_user:
        raise HTTPException(status_code=409, detail="Email already registered")

    # Create the user, its organization, the membership and the default model
    # configuration. Shared with scripts/create_superadmin.py so the two cannot
    # drift; also grants global admin when the install has no superuser yet.
    first_name, last_name = split_display_name(request.name)
    provisioned = await provision_local_user(
        email=request.email,
        password_hash=hash_password(request.password),
        first_name=first_name,
        last_name=last_name,
    )
    user = provisioned.user
    organization = provisioned.organization

    # Create JWT token
    token = create_jwt_token(user.id, request.email)

    capture_event(
        distinct_id=str(user.provider_id),
        event=PostHogEvent.SIGNED_UP,
        properties={
            "organization_id": organization.id,
            "auth_provider": "local",
        },
    )

    return AuthResponse(
        token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            name=request.name,
            organization_id=organization.id,
            provider_id=user.provider_id,
        ),
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(require_local_auth)],
)
async def login(request: LoginRequest):
    # Look up user by email
    user = await db_client.get_user_by_email(request.email)
    if not user or not user.password_hash:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Verify password
    if not verify_password(request.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if user.status != "active":
        raise HTTPException(
            status_code=403, detail="User account is not active. Please contact support."
        )

    # Create JWT token
    token = create_jwt_token(user.id, user.email)

    capture_event(
        distinct_id=str(user.provider_id),
        event=PostHogEvent.SIGNED_IN,
        properties={
            "organization_id": user.selected_organization_id,
            "auth_provider": "local",
        },
    )

    return AuthResponse(
        token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            organization_id=user.selected_organization_id,
            provider_id=user.provider_id,
        ),
    )


@router.get("/password-policy", response_model=PasswordPolicyResponse)
async def get_password_policy() -> PasswordPolicyResponse:
    """The password requirements, as data.

    Unauthenticated on purpose: both the signup page and the profile form render
    this checklist, and signup has no token yet. It leaks nothing an attacker
    could not learn by submitting one bad password.
    """
    return PasswordPolicyResponse(
        rules=[PasswordPolicyRule(**rule) for rule in describe_rules()]
    )


@router.get("/me", response_model=UserResponse)
async def get_current_user(user: UserModel = Depends(get_user)):
    return UserResponse(
        id=user.id,
        email=user.email,
        organization_id=user.selected_organization_id,
        provider_id=user.provider_id,
    )
