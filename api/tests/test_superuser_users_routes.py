"""GET/POST /superuser/users — the User Management backend.

Same harness as test_auth_routes.py: bare FastAPI app, only the router under
test, identity injected via dependency_overrides, db_client stubbed. No database.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.routes.superuser as superuser_routes
from api.routes.superuser import router
from api.services.auth import depends as auth_depends
from api.services.auth.depends import get_superuser
from api.utils.password_policy import PASSWORD_RULES

CREATED_AT = datetime(2026, 7, 31, 12, 0, tzinfo=UTC)


def _row(user_id: int, email: str, **overrides):
    row = {
        "id": user_id,
        "email": email,
        "first_name": "Ada",
        "last_name": "Lovelace",
        "is_superuser": False,
        "organization_id": 42,
        "organization_provider_id": "org_dev.com",
        "created_at": CREATED_AT,
    }
    row.update(overrides)
    return row


class _FakeDBClient:
    def __init__(self):
        self.rows: list[dict] = []
        self.total = 0
        self.list_args: dict | None = None
        self.existing_email = False
        self.provisioned_with: dict | None = None

    async def list_users_for_superadmin(self, limit=50, offset=0, query=None):
        self.list_args = {"limit": limit, "offset": offset, "query": query}
        return self.rows, self.total

    async def get_user_by_email(self, email):
        return SimpleNamespace(id=1, email=email) if self.existing_email else None


@pytest.fixture
def fake_db(monkeypatch):
    db = _FakeDBClient()
    monkeypatch.setattr(superuser_routes, "db_client", db)
    return db


@pytest.fixture
def fake_provision(monkeypatch, fake_db):
    async def _provision(
        *, email, password_hash, first_name=None, last_name=None, status="active"
    ):
        fake_db.provisioned_with = {
            "email": email,
            "password_hash": password_hash,
            "first_name": first_name,
            "last_name": last_name,
            "status": status,
        }
        domain = email.rpartition("@")[2].lower()
        return SimpleNamespace(
            user=SimpleNamespace(id=99, email=email, created_at=CREATED_AT),
            organization=SimpleNamespace(id=42, provider_id=f"org_{domain}"),
            became_first_superuser=False,
        )

    monkeypatch.setattr(superuser_routes, "provision_local_user", _provision)
    return _provision


def _client(monkeypatch, *, auth_provider="local", superuser=True):
    monkeypatch.setattr(superuser_routes, "AUTH_PROVIDER", auth_provider)
    app = FastAPI()
    app.include_router(router)
    if superuser:
        app.dependency_overrides[get_superuser] = lambda: SimpleNamespace(
            id=7, is_superuser=True
        )
    return TestClient(app, raise_server_exceptions=False)


def test_list_users_returns_a_page(fake_db, monkeypatch):
    fake_db.rows = [_row(2, "b@dev.com"), _row(1, "a@dev.com")]
    fake_db.total = 2
    client = _client(monkeypatch)

    response = client.get("/superuser/users")

    assert response.status_code == 200
    body = response.json()
    assert body["total_count"] == 2
    assert body["page"] == 1
    assert body["limit"] == 50
    assert body["total_pages"] == 1
    assert [u["email"] for u in body["users"]] == ["b@dev.com", "a@dev.com"]
    assert body["users"][0]["organization_provider_id"] == "org_dev.com"


@pytest.mark.parametrize(
    ("total", "limit", "page", "expected_pages", "expected_offset"),
    [
        (0, 50, 1, 0, 0),
        (1, 50, 1, 1, 0),
        (50, 50, 1, 1, 0),
        (51, 50, 2, 2, 50),
        (100, 25, 3, 4, 50),
        (101, 25, 1, 5, 0),
    ],
)
def test_pagination_maths(
    fake_db, monkeypatch, total, limit, page, expected_pages, expected_offset
):
    fake_db.total = total
    client = _client(monkeypatch)

    body = client.get(f"/superuser/users?page={page}&limit={limit}").json()

    assert body["total_pages"] == expected_pages
    assert fake_db.list_args["offset"] == expected_offset
    assert fake_db.list_args["limit"] == limit


def test_search_term_is_passed_through(fake_db, monkeypatch):
    client = _client(monkeypatch)

    client.get("/superuser/users?q=Ada")

    assert fake_db.list_args["query"] == "Ada"


@pytest.mark.parametrize(
    "url", ["/superuser/users?page=0", "/superuser/users?limit=101"]
)
def test_pagination_bounds_are_enforced(fake_db, monkeypatch, url):
    client = _client(monkeypatch)

    assert client.get(url).status_code == 422


@pytest.mark.parametrize(
    ("method", "path"), [("get", "/superuser/users"), ("post", "/superuser/users")]
)
def test_both_routes_are_gated_by_get_superuser(fake_db, monkeypatch, method, path):
    """Without the dependency override, get_superuser runs for real.

    An anonymous request reaches _handle_oss_auth(None), which raises 401 before
    the handler body or any database call. Asserting the db stub was never
    touched is the part that matters: the gate is a dependency, so it cannot be
    bypassed by a handler forgetting to check.
    """
    monkeypatch.setattr(superuser_routes, "AUTH_PROVIDER", "local")
    monkeypatch.setattr(auth_depends, "AUTH_PROVIDER", "local")
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app, raise_server_exceptions=False)

    # client.request rather than client.get/post: httpx's get() and delete()
    # shorthands take no json argument.
    response = client.request(method, path, json={})

    assert response.status_code == 401
    assert response.json() == {"detail": "Authorization header required"}
    assert fake_db.list_args is None
    assert fake_db.provisioned_with is None


def test_create_user_provisions_and_echoes_the_organization(
    fake_db, fake_provision, monkeypatch
):
    client = _client(monkeypatch)

    response = client.post(
        "/superuser/users",
        json={
            "email": "New.Person@Dev.com",
            "first_name": " Grace ",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 99
    assert body["organization_id"] == 42
    assert body["organization_provider_id"] == "org_dev.com"
    # Names are collapsed before being stored.
    assert fake_db.provisioned_with["first_name"] == "Grace"
    # The password reaches provisioning already hashed.
    assert fake_db.provisioned_with["password_hash"].startswith("$2")
    assert "GoodPassw0rd!" not in fake_db.provisioned_with["password_hash"]
    # A user created by an admin is never itself an admin.
    assert body["is_superuser"] is False


def test_create_user_rejects_a_duplicate_email(fake_db, fake_provision, monkeypatch):
    fake_db.existing_email = True
    client = _client(monkeypatch)

    response = client.post(
        "/superuser/users",
        json={
            "email": "taken@dev.com",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
        },
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Email already registered"}
    assert fake_db.provisioned_with is None


def test_create_user_enforces_the_password_policy(fake_db, fake_provision, monkeypatch):
    client = _client(monkeypatch)

    response = client.post(
        "/superuser/users",
        json={
            "email": "new@dev.com",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "short",
        },
    )

    assert response.status_code == 400
    # Wording comes from the policy module; the labels are design copy.
    assert PASSWORD_RULES[0].label in response.json()["detail"]
    assert fake_db.provisioned_with is None


@pytest.mark.parametrize(
    "payload",
    [
        {"first_name": "", "last_name": "H"},
        {"first_name": "   ", "last_name": "H"},
        {"first_name": "G", "last_name": ""},
        {"first_name": "G"},
        {"first_name": "a" * 101, "last_name": "H"},
    ],
)
def test_create_user_requires_both_names(fake_db, fake_provision, monkeypatch, payload):
    client = _client(monkeypatch)

    response = client.post(
        "/superuser/users",
        json={"email": "new@dev.com", "password": "GoodPassw0rd!", **payload},
    )

    assert response.status_code == 422
    assert fake_db.provisioned_with is None


def test_create_user_rejects_a_malformed_email(fake_db, fake_provision, monkeypatch):
    client = _client(monkeypatch)

    response = client.post(
        "/superuser/users",
        json={
            "email": "not-an-email",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
        },
    )

    assert response.status_code == 422
    assert fake_db.provisioned_with is None


def test_create_user_is_refused_under_a_hosted_provider(
    fake_db, fake_provision, monkeypatch
):
    """Stack Auth owns identity there, so a password account could never sign in."""
    client = _client(monkeypatch, auth_provider="stack")

    response = client.post(
        "/superuser/users",
        json={
            "email": "new@dev.com",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
        },
    )

    assert response.status_code == 400
    assert "authentication provider" in response.json()["detail"]
    assert fake_db.provisioned_with is None
