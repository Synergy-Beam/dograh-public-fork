"""Schemas for the account-settings profile page."""

from pydantic import BaseModel, Field, field_validator

# Long enough for any real name, short enough that the column and the UI agree.
MAX_NAME_LENGTH = 100


def _clean_name(value: str) -> str:
    collapsed = " ".join(value.split())
    if not collapsed:
        raise ValueError("must not be empty")
    return collapsed


class ProfileResponse(BaseModel):
    id: int
    # Rendered as the read-only "Username" field. There is no separate username
    # column; email is the account's stable human identifier.
    email: str | None
    first_name: str | None
    last_name: str | None
    is_superuser: bool
    auth_provider: str
    # Whether to render the Change Password section at all. Computed server-side
    # so the UI never has to infer it from AUTH_PROVIDER: under a hosted provider
    # the password lives with that provider, and POST /user/password answers 404
    # rather than 403 (require_local_auth), which is not a signal to branch on.
    can_change_password: bool


class ProfileUpdateRequest(BaseModel):
    first_name: str = Field(max_length=MAX_NAME_LENGTH)
    last_name: str = Field(max_length=MAX_NAME_LENGTH)

    @field_validator("first_name", "last_name")
    @classmethod
    def not_blank(cls, v: str) -> str:
        # Both are required on save per the AC. Whitespace is collapsed so
        # "  Ivan  " and "Ivan" are stored identically and "   " is rejected.
        return _clean_name(v)


class ChangePasswordRequest(BaseModel):
    new_password: str

    # Confirmation is intentionally not part of this payload. The AC treats a
    # mismatch as a client-side toast ("Password does not match!"), and sending
    # the same secret twice buys nothing server-side.
