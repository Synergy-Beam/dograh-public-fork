"""GET/PUT /user/profile and POST /user/password.

Same harness as test_auth_routes.py: a bare FastAPI app with only the router
under test, identity injected through dependency_overrides, db_client stubbed.
No database.
"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.routes.user as user_routes
from api.routes.user import router
from api.services.auth import depends as auth_depends
from api.services.auth.depends import get_user
from api.utils.auth import hash_password
from api.utils.password_policy import PASSWORD_RULES

# Must itself satisfy the policy, so that the "same as current" check is what
# rejects it rather than a rule failure firing first.
CURRENT_PASSWORD = "CurrentPass1!"


def _make_user(**overrides):
    defaults = {
        "id": 7,
        "email": "user@example.com",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "is_superuser": False,
        "password_hash": hash_password(CURRENT_PASSWORD),
        "selected_organization_id": 42,
        "provider_id": "oss_test",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class _FakeDBClient:
    def __init__(self):
        self.names: tuple | None = None
        self.password_hash: str | None = None

    async def update_user_names(self, user_id, first_name, last_name):
        self.names = (user_id, first_name, last_name)

    async def update_user_password_hash(self, user_id, password_hash):
        self.password_hash = password_hash


@pytest.fixture
def fake_db(monkeypatch):
    db = _FakeDBClient()
    monkeypatch.setattr(user_routes, "db_client", db)
    return db


def _client(user, *, auth_provider="local", monkeypatch=None):
    monkeypatch.setattr(user_routes, "AUTH_PROVIDER", auth_provider)
    monkeypatch.setattr(auth_depends, "AUTH_PROVIDER", auth_provider)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_user] = lambda: user
    return TestClient(app)


def test_get_profile_returns_identity_and_capabilities(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.get("/user/profile")

    assert response.status_code == 200
    assert response.json() == {
        "id": 7,
        "email": "user@example.com",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "is_superuser": False,
        "auth_provider": "local",
        "can_change_password": True,
    }


def test_can_change_password_is_false_under_a_hosted_provider(fake_db, monkeypatch):
    client = _client(_make_user(), auth_provider="stack", monkeypatch=monkeypatch)

    body = client.get("/user/profile").json()

    assert body["auth_provider"] == "stack"
    assert body["can_change_password"] is False


def test_can_change_password_is_false_without_a_local_hash(fake_db, monkeypatch):
    client = _client(_make_user(password_hash=None), monkeypatch=monkeypatch)

    assert client.get("/user/profile").json()["can_change_password"] is False


def test_put_profile_persists_and_echoes_the_new_names(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.put(
        "/user/profile", json={"first_name": "Grace", "last_name": "Hopper"}
    )

    assert response.status_code == 200
    assert fake_db.names == (7, "Grace", "Hopper")
    body = response.json()
    assert body["first_name"] == "Grace"
    assert body["last_name"] == "Hopper"


def test_put_profile_collapses_whitespace(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.put(
        "/user/profile", json={"first_name": "  Grace ", "last_name": "Van  Hopper "}
    )

    assert response.status_code == 200
    assert fake_db.names == (7, "Grace", "Van Hopper")


@pytest.mark.parametrize(
    "payload",
    [
        {"first_name": "", "last_name": "Hopper"},
        {"first_name": "   ", "last_name": "Hopper"},
        {"first_name": "Grace", "last_name": ""},
        {"first_name": "Grace", "last_name": "   "},
        {"last_name": "Hopper"},
        {"first_name": "Grace"},
    ],
)
def test_put_profile_requires_both_names(fake_db, monkeypatch, payload):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.put("/user/profile", json=payload)

    assert response.status_code == 422
    assert fake_db.names is None


def test_put_profile_rejects_overlong_names(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.put(
        "/user/profile", json={"first_name": "a" * 101, "last_name": "Hopper"}
    )

    assert response.status_code == 422
    assert fake_db.names is None


def test_change_password_stores_a_new_hash(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.post("/user/password", json={"new_password": "NewPassw0rd!"})

    assert response.status_code == 204
    assert fake_db.password_hash is not None
    assert fake_db.password_hash != hash_password(CURRENT_PASSWORD)
    # Stored hashed, never in the clear.
    assert "NewPassw0rd!" not in fake_db.password_hash


def test_change_password_rejects_the_current_password(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.post("/user/password", json={"new_password": CURRENT_PASSWORD})

    assert response.status_code == 400
    assert response.json() == {"detail": "New password must be different."}
    assert fake_db.password_hash is None


def test_change_password_enforces_the_policy(fake_db, monkeypatch):
    client = _client(_make_user(), monkeypatch=monkeypatch)

    response = client.post("/user/password", json={"new_password": "short"})

    assert response.status_code == 400
    # Take the wording from the policy module rather than hardcoding it — the
    # labels are the design's copy and have already changed once.
    assert PASSWORD_RULES[0].label in response.json()["detail"]
    assert fake_db.password_hash is None


def test_change_password_is_absent_under_a_hosted_provider(fake_db, monkeypatch):
    """require_local_auth answers 404, which is why the UI must gate on
    can_change_password rather than on the response status."""
    client = _client(_make_user(), auth_provider="stack", monkeypatch=monkeypatch)

    response = client.post("/user/password", json={"new_password": "NewPassw0rd!"})

    assert response.status_code == 404
    assert fake_db.password_hash is None


def test_change_password_rejects_an_account_with_no_local_password(
    fake_db, monkeypatch
):
    client = _client(_make_user(password_hash=None), monkeypatch=monkeypatch)

    response = client.post("/user/password", json={"new_password": "NewPassw0rd!"})

    assert response.status_code == 400
    assert response.json() == {"detail": "This account does not use a password."}
    assert fake_db.password_hash is None
