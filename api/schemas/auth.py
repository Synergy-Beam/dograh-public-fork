from pydantic import BaseModel, EmailStr, field_validator

from api.utils.password_policy import PasswordPolicyError, validate_password


class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    name: str | None = None

    @field_validator("password")
    @classmethod
    def password_meets_policy(cls, v: str) -> str:
        # Delegates to api/utils/password_policy so signup and change-password
        # can never enforce different rules. Currently equivalent to the old
        # `len(v) < 8` check.
        try:
            validate_password(v)
        except PasswordPolicyError as exc:
            raise ValueError(str(exc)) from exc
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: int
    email: str | None
    name: str | None = None
    organization_id: int | None = None
    provider_id: str | None = None


class AuthResponse(BaseModel):
    token: str
    user: UserResponse


class PasswordPolicyRule(BaseModel):
    id: str
    label: str


class PasswordPolicyResponse(BaseModel):
    """Serves api/utils/password_policy's rules so the UI checklist is generated
    rather than duplicated — the signup page previously hard-coded its own copy."""

    rules: list[PasswordPolicyRule]
