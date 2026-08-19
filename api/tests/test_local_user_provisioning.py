"""Provisioning of local (OSS) accounts and the global-admin bootstrap.

Follows the harness style of test_auth_routes.py: no database, dependencies and
db_client methods replaced with stubs, assertions on the call sequence and on
what the route returns.

Not covered here, and deliberately so: the SQL in
UserClient.promote_user_to_superuser_if_none. Its correctness is the advisory
lock plus the NOT EXISTS predicate, which only a real Postgres can demonstrate.
See test_promote_user_to_superuser_if_none_is_not_covered_here below.
"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.routes.auth as auth_routes
from api.routes.auth import router
from api.services.auth import provisioning


def _make_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    return app


class _FakeDBClient:
    """Records calls so tests can assert the provisioning sequence."""

    def __init__(self, *, promote_result: bool = True, existing_email: bool = False):
        self.calls: list[str] = []
        self.promote_result = promote_result
        self.existing_email = existing_email
        self.superuser_set_to: bool | None = None
        self.org_provider_id: str | None = None
        self.created_names: tuple | None = None
        # Whether get_or_create_organization_by_provider_id reports the org as
        # newly created. False simulates a second account at the same domain.
        self.org_was_created = True
        self.org_config_upserts: list[tuple] = []

    async def get_user_by_email(self, email):
        self.calls.append("get_user_by_email")
        if self.existing_email:
            return SimpleNamespace(id=1, email=email, is_superuser=False)
        return None

    async def create_user_with_email(
        self, email, password_hash, first_name=None, last_name=None, status="active"
    ):
        self.calls.append("create_user_with_email")
        assert password_hash.startswith("$2"), "password must arrive hashed"
        self.created_names = (first_name, last_name)
        return SimpleNamespace(
            id=7,
            email=email,
            provider_id="oss_test_provider",
            is_superuser=False,
            first_name=first_name,
            last_name=last_name,
            status=status,
        )

    async def get_or_create_organization_by_provider_id(self, org_provider_id, user_id):
        self.calls.append("get_or_create_organization")
        self.org_provider_id = org_provider_id
        return (
            SimpleNamespace(id=42, provider_id=org_provider_id),
            self.org_was_created,
        )

    async def add_user_to_organization(self, user_id, organization_id):
        self.calls.append("add_user_to_organization")

    async def update_user_selected_organization(self, user_id, organization_id):
        self.calls.append("update_user_selected_organization")
        assert organization_id == 42

    async def promote_user_to_superuser_if_none(self, user_id):
        self.calls.append("promote_user_to_superuser_if_none")
        return self.promote_result

    async def set_user_superuser(self, user_id, is_superuser):
        self.calls.append("set_user_superuser")
        self.superuser_set_to = is_superuser

    async def update_user_configuration(self, user_id, config):
        self.calls.append("update_user_configuration")

    async def upsert_configuration(self, organization_id, key, value):
        self.calls.append("upsert_configuration")
        self.org_config_upserts.append((organization_id, key))


@pytest.fixture
def fake_db(monkeypatch):
    db = _FakeDBClient()
    monkeypatch.setattr(provisioning, "db_client", db)
    monkeypatch.setattr(auth_routes, "db_client", db)

    # The MPS service key is an outbound HTTP call; returning None exercises the
    # "no default configuration" path without touching the network.
    async def _no_mps_config(user_id, organization_id, provider_id):
        return None

    monkeypatch.setattr(
        provisioning, "create_user_configuration_with_mps_key", _no_mps_config
    )
    return db


def test_signup_provisions_org_membership_and_selected_org(fake_db, monkeypatch):
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)
    client = TestClient(_make_test_app())

    response = client.post(
        "/auth/signup",
        json={
            "email": "First@Example.com",
            "password": "password123",
            "name": "First User",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == 7
    assert body["user"]["organization_id"] == 42
    assert body["token"]

    # Signup's single `name` field is split into the two columns the profile page
    # uses. Previously this value was accepted and silently discarded.
    assert fake_db.created_names == ("First", "User")

    # The order matters: selected_organization_id must be set, otherwise
    # get_user_with_selected_organization raises for this account.
    assert fake_db.calls == [
        "get_user_by_email",
        "create_user_with_email",
        "get_or_create_organization",
        "add_user_to_organization",
        "update_user_selected_organization",
        "promote_user_to_superuser_if_none",
    ]


def test_signup_still_succeeds_when_promotion_is_declined(fake_db, monkeypatch):
    """A brand admin already exists, so this signup must not become admin."""
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)
    fake_db.promote_result = False
    client = TestClient(_make_test_app())

    response = client.post(
        "/auth/signup",
        json={"email": "second@example.com", "password": "password123"},
    )

    assert response.status_code == 200
    assert "promote_user_to_superuser_if_none" in fake_db.calls
    # Nothing forces the flag on in the signup path.
    assert "set_user_superuser" not in fake_db.calls
    assert fake_db.superuser_set_to is None


def test_signup_rejects_duplicate_email(fake_db, monkeypatch):
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)
    fake_db.existing_email = True
    client = TestClient(_make_test_app())

    response = client.post(
        "/auth/signup",
        json={"email": "taken@example.com", "password": "password123"},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Email already registered"}
    assert "create_user_with_email" not in fake_db.calls


def test_default_model_configuration_failure_does_not_fail_signup(fake_db, monkeypatch):
    """An unreachable MPS must not stop accounts from being created."""
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)

    async def _boom(user_id, organization_id, provider_id):
        raise RuntimeError("MPS unreachable")

    monkeypatch.setattr(provisioning, "create_user_configuration_with_mps_key", _boom)
    client = TestClient(_make_test_app())

    response = client.post(
        "/auth/signup",
        json={"email": "user@example.com", "password": "password123"},
    )

    assert response.status_code == 200
    assert "promote_user_to_superuser_if_none" in fake_db.calls


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        ("admin@dev.com", "org_dev.com"),
        ("hr@dev.com", "org_dev.com"),
        ("someone@other.com", "org_other.com"),
        ("Mixed@CASE.Com", "org_case.com"),
        ("a@sub.domain.co.uk", "org_sub.domain.co.uk"),
        # Rightmost @ wins, matching how the address actually parses.
        ("odd@name@dev.com", "org_dev.com"),
    ],
)
def test_organization_is_derived_from_the_mail_domain(email, expected):
    assert provisioning.organization_provider_id_for_email(email) == expected


@pytest.mark.parametrize(
    "email",
    [
        "no-domain",  # no @ at all — must not silently become org_no-domain
        "trailing@",
        "@leading.com",
        "   @dev.com",
        "",
    ],
)
def test_organization_derivation_rejects_malformed_addresses(email):
    with pytest.raises(ValueError):
        provisioning.organization_provider_id_for_email(email)


def test_signup_joins_the_organization_for_its_domain(fake_db, monkeypatch):
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)
    client = TestClient(_make_test_app())

    client.post(
        "/auth/signup",
        json={"email": "First@Example.com", "password": "password123"},
    )

    assert fake_db.org_provider_id == "org_example.com"


def test_second_member_does_not_overwrite_the_org_model_configuration(
    fake_db, monkeypatch
):
    """The regression that domain grouping introduces if left unguarded.

    Two accounts at one domain share an organization, so the second signup must
    not replace that organization's MODEL_CONFIGURATION_V2 with its own key.
    """
    monkeypatch.setattr(auth_routes, "ENABLE_SIGNUP", True)
    fake_db.org_was_created = False

    async def _some_mps_config(user_id, organization_id, provider_id):
        return {"llm": {}}

    monkeypatch.setattr(
        provisioning, "create_user_configuration_with_mps_key", _some_mps_config
    )
    client = TestClient(_make_test_app())

    response = client.post(
        "/auth/signup",
        json={"email": "second@example.com", "password": "password123"},
    )

    assert response.status_code == 200
    # The user-scoped configuration is still written.
    assert "update_user_configuration" in fake_db.calls
    # The organization-scoped one is not.
    assert fake_db.org_config_upserts == []


@pytest.mark.skip(
    reason=(
        "promote_user_to_superuser_if_none is only meaningful against a real "
        "Postgres: what makes it correct is pg_advisory_xact_lock serialising "
        "concurrent callers plus the NOT EXISTS predicate, and neither can be "
        "observed with a stubbed session. Verify manually on a clean database: "
        "sign up twice and assert exactly one row has is_superuser = true."
    )
)
def test_promote_user_to_superuser_if_none_is_not_covered_here():
    raise AssertionError("placeholder for the integration test")
