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

    async def get_user_by_email(self, email):
        self.calls.append("get_user_by_email")
        if self.existing_email:
            return SimpleNamespace(id=1, email=email, is_superuser=False)
        return None

    async def create_user_with_email(self, email, password_hash, name=None):
        self.calls.append("create_user_with_email")
        assert password_hash.startswith("$2"), "password must arrive hashed"
        return SimpleNamespace(
            id=7, email=email, provider_id="oss_test_provider", is_superuser=False
        )

    async def get_or_create_organization_by_provider_id(self, org_provider_id, user_id):
        self.calls.append("get_or_create_organization")
        assert org_provider_id == "org_oss_test_provider"
        return SimpleNamespace(id=42, provider_id=org_provider_id), True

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
