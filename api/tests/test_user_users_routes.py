"""GET/POST/PATCH /user/users — org-level User Management.

The org-facing counterpart of test_superuser_users_routes.py, and the same
harness: bare FastAPI app, only the router under test, identity injected via
dependency_overrides, db_client stubbed. No database.

What is distinct about these routes, and therefore what these tests focus on:
they are open to any organization member, they see exactly one organization,
and the global admin account must be invisible to them — absent from the list
and a 404 on update.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.routes.user as user_routes
from api.routes.user import router
from api.services.auth import depends as auth_depends
from api.services.auth.depends import get_user_with_selected_organization
from api.utils.password_policy import PASSWORD_RULES

CREATED_AT = datetime(2026, 7, 31, 12, 0, tzinfo=UTC)

ORG_ID = 42
ORG_PROVIDER_ID = "org_dev.com"


def _user_row(user_id: int, email: str, **overrides):
    row = SimpleNamespace(
        id=user_id,
        email=email,
        first_name="Ada",
        last_name="Lovelace",
        is_superuser=False,
        status="active",
        created_at=CREATED_AT,
        password_hash="$2b$fake",
    )
    for key, value in overrides.items():
        setattr(row, key, value)
    return row


class _FakeDBClient:
    def __init__(self):
        self.rows: list[SimpleNamespace] = []
        self.total = 0
        self.list_args: dict | None = None
        self.existing_email = False
        self.organization = SimpleNamespace(id=ORG_ID, provider_id=ORG_PROVIDER_ID)
        self.users_by_id: dict[int, SimpleNamespace] = {}
        self.members: set[int] = set()
        self.updated_with: dict | None = None
        self.provisioned_with: dict | None = None

    async def list_users_for_organization(self, organization_id, limit=50, offset=0):
        self.list_args = {
            "organization_id": organization_id,
            "limit": limit,
            "offset": offset,
        }
        return self.rows, self.total

    async def get_organization_by_id(self, organization_id):
        return self.organization

    async def get_user_by_email(self, email):
        return SimpleNamespace(id=1, email=email) if self.existing_email else None

    async def get_user_by_id(self, user_id):
        return self.users_by_id.get(user_id)

    async def is_user_member_of_organization(self, user_id, organization_id):
        return organization_id == ORG_ID and user_id in self.members

    async def update_user(self, user_id, data):
        self.updated_with = {"user_id": user_id, "data": data}
        row = self.users_by_id[user_id]
        for key, value in data.items():
            setattr(row, key, value)
        return row


@pytest.fixture
def fake_db(monkeypatch):
    db = _FakeDBClient()
    monkeypatch.setattr(user_routes, "db_client", db)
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
            organization=SimpleNamespace(id=ORG_ID, provider_id=f"org_{domain}"),
            became_first_superuser=False,
        )

    monkeypatch.setattr(user_routes, "provision_local_user", _provision)
    return _provision


def _client(monkeypatch, *, auth_provider="local", authenticated=True):
    monkeypatch.setattr(user_routes, "AUTH_PROVIDER", auth_provider)
    app = FastAPI()
    app.include_router(router)
    if authenticated:
        app.dependency_overrides[get_user_with_selected_organization] = (
            lambda: SimpleNamespace(
                id=7, is_superuser=False, selected_organization_id=ORG_ID
            )
        )
    return TestClient(app, raise_server_exceptions=False)


def test_list_users_returns_the_callers_organization_page(fake_db, monkeypatch):
    fake_db.rows = [_user_row(2, "b@dev.com"), _user_row(1, "a@dev.com")]
    fake_db.total = 2
    client = _client(monkeypatch)

    response = client.get("/user/users")

    assert response.status_code == 200
    body = response.json()
    assert body["total_count"] == 2
    assert body["page"] == 1
    assert body["limit"] == 50
    assert body["total_pages"] == 1
    assert [u["email"] for u in body["users"]] == ["b@dev.com", "a@dev.com"]
    assert body["users"][0]["status"] == "active"
    # The query is scoped to the caller's organization, not client input.
    assert fake_db.list_args["organization_id"] == ORG_ID


def test_list_users_paginates(fake_db, monkeypatch):
    fake_db.total = 101
    client = _client(monkeypatch)

    body = client.get("/user/users?page=3&limit=25").json()

    assert body["total_pages"] == 5
    assert fake_db.list_args == {
        "organization_id": ORG_ID,
        "limit": 25,
        "offset": 50,
    }


@pytest.mark.parametrize("url", ["/user/users?page=0", "/user/users?limit=101"])
def test_pagination_bounds_are_enforced(fake_db, monkeypatch, url):
    client = _client(monkeypatch)

    assert client.get(url).status_code == 422


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/user/users"),
        ("post", "/user/users"),
        ("patch", "/user/users/1"),
    ],
)
def test_routes_require_authentication(fake_db, monkeypatch, method, path):
    """Without the dependency override, get_user runs for real.

    An anonymous request reaches _handle_oss_auth(None), which raises 401
    before the handler body or any database call.
    """
    monkeypatch.setattr(auth_depends, "AUTH_PROVIDER", "local")
    client = _client(monkeypatch, authenticated=False)

    response = client.request(method, path, json={})

    assert response.status_code == 401
    assert response.json() == {"detail": "Authorization header required"}
    assert fake_db.list_args is None
    assert fake_db.provisioned_with is None


def test_create_user_provisions_into_the_callers_organization(
    fake_db, fake_provision, monkeypatch
):
    client = _client(monkeypatch)

    response = client.post(
        "/user/users",
        json={
            "email": "New.Person@Dev.com",
            "first_name": " Grace ",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
            "status": "inactive",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 99
    assert body["status"] == "inactive"
    # Names are collapsed before being stored.
    assert fake_db.provisioned_with["first_name"] == "Grace"
    assert fake_db.provisioned_with["status"] == "inactive"
    # The password reaches provisioning already hashed.
    assert fake_db.provisioned_with["password_hash"].startswith("$2")
    assert "GoodPassw0rd!" not in fake_db.provisioned_with["password_hash"]


def test_create_user_rejects_a_foreign_mail_domain(
    fake_db, fake_provision, monkeypatch
):
    """The tenancy check: the domain decides the workspace, so a domain that is
    not the caller's organization would create an account in someone else's."""
    client = _client(monkeypatch)

    response = client.post(
        "/user/users",
        json={
            "email": "intruder@other.com",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "GoodPassw0rd!",
        },
    )

    assert response.status_code == 400
    assert "organization" in response.json()["detail"]
    assert fake_db.provisioned_with is None


def test_create_user_rejects_a_duplicate_email(fake_db, fake_provision, monkeypatch):
    fake_db.existing_email = True
    client = _client(monkeypatch)

    response = client.post(
        "/user/users",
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
        "/user/users",
        json={
            "email": "new@dev.com",
            "first_name": "Grace",
            "last_name": "Hopper",
            "password": "short",
        },
    )

    assert response.status_code == 400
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
        {"first_name": "G", "last_name": "H", "status": "banned"},
    ],
)
def test_create_user_validates_the_payload(
    fake_db, fake_provision, monkeypatch, payload
):
    client = _client(monkeypatch)

    response = client.post(
        "/user/users",
        json={"email": "new@dev.com", "password": "GoodPassw0rd!", **payload},
    )

    assert response.status_code == 422
    assert fake_db.provisioned_with is None


def test_create_user_is_refused_under_a_hosted_provider(
    fake_db, fake_provision, monkeypatch
):
    """Stack Auth owns identity there, so a password account could never sign in."""
    client = _client(monkeypatch, auth_provider="stack")

    response = client.post(
        "/user/users",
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


def test_update_user_edits_a_member_of_the_callers_organization(
    fake_db, monkeypatch
):
    fake_db.users_by_id[5] = _user_row(5, "ada@dev.com")
    fake_db.members.add(5)
    client = _client(monkeypatch)

    response = client.patch(
        "/user/users/5",
        json={"first_name": "Grace", "status": "inactive"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["first_name"] == "Grace"
    assert body["status"] == "inactive"
    assert fake_db.updated_with == {
        "user_id": 5,
        "data": {"first_name": "Grace", "status": "inactive"},
    }


def test_update_user_hashes_a_new_password(fake_db, monkeypatch):
    fake_db.users_by_id[5] = _user_row(5, "ada@dev.com")
    fake_db.members.add(5)
    client = _client(monkeypatch)

    response = client.patch("/user/users/5", json={"password": "GoodPassw0rd!"})

    assert response.status_code == 200
    stored = fake_db.updated_with["data"]
    assert "password" not in stored
    assert stored["password_hash"].startswith("$2")
    assert "GoodPassw0rd!" not in stored["password_hash"]


def test_update_user_enforces_the_password_policy(fake_db, monkeypatch):
    fake_db.users_by_id[5] = _user_row(5, "ada@dev.com")
    fake_db.members.add(5)
    client = _client(monkeypatch)

    response = client.patch("/user/users/5", json={"password": "short"})

    assert response.status_code == 400
    assert PASSWORD_RULES[0].label in response.json()["detail"]
    assert fake_db.updated_with is None


def test_update_user_404s_for_a_nonmember(fake_db, monkeypatch):
    """A user in another organization must be unreachable, id or no id."""
    fake_db.users_by_id[5] = _user_row(5, "elsewhere@other.com")
    client = _client(monkeypatch)

    response = client.patch("/user/users/5", json={"first_name": "Grace"})

    assert response.status_code == 404
    assert fake_db.updated_with is None


def test_update_user_404s_for_the_global_admin(fake_db, monkeypatch):
    """The deployment account is a member of the organization but must be
    indistinguishable from a missing row for organization users."""
    fake_db.users_by_id[5] = _user_row(5, "admin@dev.com", is_superuser=True)
    fake_db.members.add(5)
    client = _client(monkeypatch)

    response = client.patch("/user/users/5", json={"first_name": "Grace"})

    assert response.status_code == 404
    assert fake_db.updated_with is None


def test_update_user_with_no_fields_changes_nothing(fake_db, monkeypatch):
    fake_db.users_by_id[5] = _user_row(5, "ada@dev.com")
    fake_db.members.add(5)
    client = _client(monkeypatch)

    response = client.patch("/user/users/5", json={})

    assert response.status_code == 200
    assert response.json()["email"] == "ada@dev.com"
    assert fake_db.updated_with is None
