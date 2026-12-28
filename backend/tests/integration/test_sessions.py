import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update

from evalforge.models import ApiKey, BrowserSession
from evalforge.projects import create_api_key, create_project
from evalforge.settings import get_settings
from tests.integration.test_api import ADMIN, app, ok  # noqa: F401

DASHBOARD = {"X-EvalForge": "dashboard"}


@pytest.fixture
def browser(app):  # noqa: F811
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def admin(app):  # noqa: F811
    return TestClient(app, headers=ADMIN, raise_server_exceptions=False)


@pytest.fixture
def project_key(db, project):
    key = create_api_key(db, project.id, {"read", "write"}, name="laptop")
    db.commit()
    return key


@pytest.fixture
def signed_in(browser, project_key):
    ok(browser.post("/session", json={"key": project_key}), 201)
    return browser


def test_cookie_works_like_the_key(browser, project, project_key):
    r = browser.post("/session", json={"key": project_key})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 201 and "httponly" in cookie and "samesite=strict" in cookie
    assert "secure" not in cookie and "path=/;" in cookie + ";"
    body = r.json()
    assert (body["admin"], body["scopes"]) == (False, ["read", "write"])
    assert body["project"]["id"] == str(project.id)
    assert project_key not in r.text and project_key not in cookie
    assert ok(browser.get("/session")) == body
    assert browser.get("/datasets").status_code == 200


def test_cookie_is_secure_over_https(app, project_key):  # noqa: F811
    r = TestClient(app, base_url="https://testserver").post("/session", json={"key": project_key})
    assert "secure" in r.headers["set-cookie"].lower()


def test_only_the_hash_of_the_token_is_stored(db, signed_in):
    token = signed_in.cookies["evalforge_session"]
    row = db.scalars(select(BrowserSession)).one()
    assert len(row.token_hash) == 64 and row.token_hash != token


def test_admin_session_has_no_project(browser, project):
    assert ok(browser.post("/session", json={"key": "test-admin-key"}), 201) == {
        "admin": True,
        "scopes": ["ingest", "read", "write"],
        "project": None,
    }
    assert ok(browser.get("/projects"))["items"][0]["id"] == str(project.id)
    assert browser.get("/datasets").status_code == 422  # a project must still be named


def test_write_with_a_cookie_needs_the_dashboard_header(signed_in):
    assert signed_in.post("/datasets", json={"name": "a"}).status_code == 403
    assert signed_in.delete("/session").status_code == 403
    assert signed_in.post("/datasets", json={"name": "a"}, headers=DASHBOARD).status_code == 201


def test_a_key_in_the_header_wins_over_the_cookie(signed_in):
    assert signed_in.get("/datasets", headers={"Authorization": "Bearer ef_wrong"}).status_code == 401
    assert signed_in.post("/projects", json={}, headers=ADMIN).status_code == 422  # admin, no CSRF header


def test_scopes_apply_to_the_cookie_too(browser, db, project):
    key = create_api_key(db, project.id, {"read"})
    db.commit()
    ok(browser.post("/session", json={"key": key}), 201)
    assert browser.post("/datasets", json={"name": "a"}, headers=DASHBOARD).status_code == 403


@pytest.mark.parametrize("end", ["sign_out", "revoke_key", "expire", "change_admin_key"])
def test_session_ends(end, browser, admin, db, project, project_key, monkeypatch):
    key = "test-admin-key" if end == "change_admin_key" else project_key
    ok(browser.post("/session", json={"key": key}), 201)
    headers = {"X-Project-Id": str(project.id)}
    ok(browser.get("/datasets", headers=headers))
    if end == "sign_out":
        token = browser.cookies["evalforge_session"]
        assert browser.delete("/session", headers=DASHBOARD).status_code == 204
        assert "evalforge_session" not in browser.cookies
        browser.cookies.set("evalforge_session", token)  # a stolen copy is dead too
    elif end == "revoke_key":
        key_id = db.scalars(select(ApiKey.id)).one()
        ok(admin.post(f"/projects/{project.id}/api-keys/{key_id}/revoke"))
    elif end == "expire":
        db.execute(update(BrowserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    else:
        monkeypatch.setattr(get_settings(), "admin_key", SecretStr("another-admin-key"))
    assert browser.get("/datasets", headers=headers).status_code == 401
    assert browser.get("/session").status_code == 401


def test_wrong_key_is_401_and_sets_no_cookie(browser):
    r = browser.post("/session", json={"key": "ef_nope"})
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_a_made_up_cookie_is_401(browser):
    browser.cookies.set("evalforge_session", "nope")
    assert browser.get("/session").status_code == 401


def test_session_cannot_reach_another_project(signed_in, db):
    other = create_project(db, "Other", "dev", "llm")
    db.commit()
    assert signed_in.get("/datasets", headers={"X-Project-Id": str(other.id)}).status_code == 404


def test_revoked_key_is_401_and_listed_as_revoked(admin, browser, project):
    url = f"/projects/{project.id}/api-keys"
    key = ok(admin.post(url, json={"scopes": ["read"], "name": "CI"}), 201)["key"]
    row = ok(admin.get(url))["items"][0]
    assert (row["name"], row["last4"], row["scopes"], row["revoked_at"]) == ("CI", key[-4:], ["read"], None)
    first = ok(admin.post(f"{url}/{row['id']}/revoke"))
    assert first["revoked_at"] and ok(admin.post(f"{url}/{row['id']}/revoke")) == first
    assert ok(admin.get(url))["items"] == [first]
    assert browser.get("/datasets", headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_key_list_never_contains_a_key_or_its_hash(admin, db, project, project_key):
    text = admin.get(f"/projects/{project.id}/api-keys").text
    assert project_key not in text and db.scalars(select(ApiKey.key_hash)).one() not in text


def test_key_routes_check_the_project(admin, db, project, project_key):
    other = create_project(db, "Other", "dev", "llm")
    db.commit()
    key_id = db.scalars(select(ApiKey.id)).one()
    assert admin.post(f"/projects/{other.id}/api-keys/{key_id}/revoke").status_code == 404
    assert admin.get(f"/projects/{uuid.uuid4()}/api-keys").status_code == 404
    assert ok(admin.get(f"/projects/{other.id}/api-keys"))["items"] == []


def test_project_key_cannot_list_or_revoke_keys(signed_in, db, project):
    key_id = db.scalars(select(ApiKey.id)).one()
    url = f"/projects/{project.id}/api-keys"
    assert signed_in.get(url).status_code == 403
    assert signed_in.post(f"{url}/{key_id}/revoke", headers=DASHBOARD).status_code == 403


def test_admin_opens_one_project_even_when_archived(admin, signed_in, project):
    ok(admin.post(f"/projects/{project.id}/archive"))
    assert ok(admin.get(f"/projects/{project.id}"))["archived_at"]
    assert admin.get(f"/projects/{uuid.uuid4()}").status_code == 404
    assert signed_in.get(f"/projects/{project.id}").status_code == 403
