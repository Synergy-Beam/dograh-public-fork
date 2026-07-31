"""The password policy module and the endpoint that publishes it."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.auth import router
from api.schemas.auth import SignupRequest
from api.utils.password_policy import (
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
    PASSWORD_RULES,
    PasswordPolicyError,
    describe_rules,
    evaluate_password,
    validate_password,
)


def test_rule_ids_are_unique_and_stable():
    # The UI keys its checklist rows on these ids, so a duplicate would silently
    # collapse two rows into one.
    ids = [rule.id for rule in PASSWORD_RULES]
    assert len(ids) == len(set(ids))
    assert "min_length" in ids


def test_min_length_boundary():
    too_short = "a" * (MIN_PASSWORD_LENGTH - 1)
    exactly_long_enough = "a" * MIN_PASSWORD_LENGTH

    with pytest.raises(PasswordPolicyError) as exc:
        validate_password(too_short)
    assert exc.value.failed_rule_ids == ["min_length"]

    validate_password(exactly_long_enough)


def test_bcrypt_byte_ceiling_is_enforced():
    """bcrypt silently weakens anything past 72 bytes, so reject it loudly."""
    validate_password("a" * MAX_PASSWORD_BYTES)

    with pytest.raises(PasswordPolicyError) as exc:
        validate_password("a" * (MAX_PASSWORD_BYTES + 1))
    assert exc.value.failed_rule_ids == ["max_bytes"]


def test_byte_ceiling_counts_bytes_not_characters():
    # Multi-byte characters hit the bcrypt limit sooner than len() suggests.
    password = "é" * 40  # 80 bytes in UTF-8, 40 characters
    assert len(password) < MAX_PASSWORD_BYTES
    with pytest.raises(PasswordPolicyError):
        validate_password(password)


def test_evaluate_password_never_raises_and_covers_every_rule():
    result = evaluate_password("")
    assert set(result) == {rule.id for rule in PASSWORD_RULES}
    assert result["min_length"] is False
    assert evaluate_password("a" * MIN_PASSWORD_LENGTH)["min_length"] is True


def test_describe_rules_is_serialisable_data():
    described = describe_rules()
    assert described == [
        {"id": rule.id, "label": rule.label} for rule in PASSWORD_RULES
    ]
    assert all(
        isinstance(entry["label"], str) and entry["label"] for entry in described
    )


def test_signup_schema_delegates_to_the_policy():
    """Signup and change-password must not be able to diverge."""
    with pytest.raises(ValueError):
        SignupRequest(email="user@example.com", password="short")

    request = SignupRequest(
        email="user@example.com", password="a" * MIN_PASSWORD_LENGTH
    )
    assert request.password == "a" * MIN_PASSWORD_LENGTH


def test_password_policy_endpoint_serves_the_rules():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.get("/auth/password-policy")

    assert response.status_code == 200
    assert response.json() == {"rules": describe_rules()}


def test_password_policy_endpoint_needs_no_auth(monkeypatch):
    """The signup page renders the checklist before any token exists."""
    from api.services.auth import depends as auth_depends

    monkeypatch.setattr(auth_depends, "AUTH_PROVIDER", "stack")
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    assert client.get("/auth/password-policy").status_code == 200
