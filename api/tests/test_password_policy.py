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
    SIGNUP_PASSWORD_RULES,
    PasswordPolicyError,
    describe_rules,
    evaluate_password,
    validate_password,
)

# Satisfies every rule in PASSWORD_RULES: length, digit, uppercase, symbol.
VALID_PASSWORD = "Passw0rd!"


def test_rule_ids_are_unique_and_stable():
    # The UI keys its checklist rows on these ids, so a duplicate would silently
    # collapse two rows into one.
    ids = [rule.id for rule in PASSWORD_RULES]
    assert len(ids) == len(set(ids))
    assert ids == ["min_length", "digit", "uppercase", "symbol"]


def test_a_password_meeting_every_rule_is_accepted():
    validate_password(VALID_PASSWORD)


@pytest.mark.parametrize(
    ("password", "expected_failure"),
    [
        ("Pw0rd!", "min_length"),
        ("Password!", "digit"),
        ("passw0rd!", "uppercase"),
        ("Passw0rdd", "symbol"),
    ],
)
def test_each_rule_is_enforced_independently(password, expected_failure):
    with pytest.raises(PasswordPolicyError) as exc:
        validate_password(password)
    assert exc.value.failed_rule_ids == [expected_failure]


def test_min_length_boundary():
    with pytest.raises(PasswordPolicyError) as exc:
        validate_password("Pw0rd!x")  # 7 characters, everything else satisfied
    assert exc.value.failed_rule_ids == ["min_length"]

    validate_password("Pw0rd!xy")  # 8 characters


def test_every_failed_rule_is_reported_not_just_the_first():
    with pytest.raises(PasswordPolicyError) as exc:
        validate_password("abc")
    assert exc.value.failed_rule_ids == ["min_length", "digit", "uppercase", "symbol"]


def test_signup_keeps_the_weaker_historical_rule_set():
    """Signup is being removed, so it is deliberately not tightened."""
    assert [rule.id for rule in SIGNUP_PASSWORD_RULES] == ["min_length"]
    validate_password("password", SIGNUP_PASSWORD_RULES)

    # The same value fails the real policy.
    with pytest.raises(PasswordPolicyError):
        validate_password("password")


def test_bcrypt_byte_ceiling_is_enforced():
    """bcrypt silently weakens anything past 72 bytes, so reject it loudly."""
    at_limit = "Aa1!" + "b" * (MAX_PASSWORD_BYTES - 4)
    assert len(at_limit.encode("utf-8")) == MAX_PASSWORD_BYTES
    validate_password(at_limit)

    with pytest.raises(PasswordPolicyError) as exc:
        validate_password(at_limit + "b")
    assert exc.value.failed_rule_ids == ["max_bytes"]


def test_byte_ceiling_counts_bytes_not_characters():
    # Multi-byte characters hit the bcrypt limit sooner than len() suggests.
    password = "Aa1!" + "é" * 40  # 84 bytes in UTF-8, 44 characters
    assert len(password) < MAX_PASSWORD_BYTES
    with pytest.raises(PasswordPolicyError) as exc:
        validate_password(password)
    assert exc.value.failed_rule_ids == ["max_bytes"]


def test_evaluate_password_never_raises_and_covers_every_rule():
    result = evaluate_password("")
    assert set(result) == {rule.id for rule in PASSWORD_RULES}
    assert all(satisfied is False for satisfied in result.values())
    assert all(evaluate_password(VALID_PASSWORD).values())


def test_describe_rules_is_serialisable_data():
    described = describe_rules()
    assert described == [
        {"id": rule.id, "label": rule.label} for rule in PASSWORD_RULES
    ]
    assert all(
        isinstance(entry["label"], str) and entry["label"] for entry in described
    )


def test_signup_schema_validates_through_the_policy_module():
    with pytest.raises(ValueError):
        SignupRequest(email="user@example.com", password="short")

    # Only the length rule applies here — see SIGNUP_PASSWORD_RULES.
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
