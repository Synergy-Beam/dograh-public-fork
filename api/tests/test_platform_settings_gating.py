"""Platform Settings is global-admin only, enforced server-side.

The account menu hides the entry and /settings has a client guard, but neither is
enforcement — this is. Writing organization preferences or Langfuse credentials
changes org-wide configuration, and Langfuse credentials are secrets.

Reading preferences is deliberately NOT gated; see the comment on get_preferences.
"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.organization import router
from api.services.auth.depends import (
    get_superuser_with_selected_organization,
    get_user_with_selected_organization,
)

WRITE_ROUTES = [
    ("put", "/organizations/preferences"),
    ("post", "/organizations/langfuse-credentials"),
    ("delete", "/organizations/langfuse-credentials"),
]
READ_ROUTES = [
    ("get", "/organizations/langfuse-credentials"),
]


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/organizations")
    return app


def _member():
    return SimpleNamespace(id=7, is_superuser=False, selected_organization_id=42)


@pytest.mark.parametrize(("method", "path"), WRITE_ROUTES + READ_ROUTES)
def test_admin_only_routes_use_the_superuser_dependency(method, path):
    """Overriding only the non-admin dependency must not open these routes.

    If a route were still declared with get_user_with_selected_organization, this
    override would satisfy it and the request would succeed — so a 403 here proves
    the route asks for the admin dependency instead.
    """
    app = _app()
    app.dependency_overrides[get_user_with_selected_organization] = _member
    client = TestClient(app, raise_server_exceptions=False)

    # client.request, not the get/delete shorthands — those take no json argument.
    response = client.request(method, path, json={})

    assert response.status_code != 200, (
        f"{method.upper()} {path} is reachable without the global admin role"
    )


@pytest.mark.parametrize(("method", "path"), WRITE_ROUTES + READ_ROUTES)
def test_a_non_admin_is_refused_with_403(method, path):
    app = _app()

    async def _refuse():
        from fastapi import HTTPException

        raise HTTPException(
            status_code=403, detail="Access denied. Superuser privileges required."
        )

    app.dependency_overrides[get_superuser_with_selected_organization] = _refuse
    client = TestClient(app, raise_server_exceptions=False)

    # client.request, not the get/delete shorthands — those take no json argument.
    response = client.request(method, path, json={})

    assert response.status_code == 403


def test_reading_preferences_stays_open_to_ordinary_members():
    """Gating this read would 403 every non-admin out of the whole app.

    OrgConfigContext fetches it on every authenticated page load and treats a
    failure as fatal, because the response carries app-wide feature flags.
    """
    app = _app()
    app.dependency_overrides[get_user_with_selected_organization] = _member
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/organizations/preferences")

    # Not 403: the dependency accepted an ordinary member. Whatever the handler
    # then does with the database is out of scope for this test.
    assert response.status_code != 403
