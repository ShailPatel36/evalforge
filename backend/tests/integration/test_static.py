import pytest
from fastapi.testclient import TestClient

from evalforge.api.app import create_app
from evalforge.settings import get_settings
from tests.integration.test_api import app, client  # noqa: F401


@pytest.fixture
def dist(tmp_path, monkeypatch):
    built = tmp_path / "dist"
    (built / "assets").mkdir(parents=True)
    (built / "index.html").write_text("<!doctype html><title>EvalForge</title>", encoding="utf-8")
    (built / "assets" / "index-abc123.js").write_text("export {}", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("private", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "frontend_dist", built)
    return built


def test_app_paths_serve_the_page_and_the_api_is_untouched(client, dist):  # noqa: F811
    for path in ("/app/", "/app/sign-in", "/app/p/x/runs/y"):
        page = client.get(path)
        assert page.status_code == 200 and "text/html" in page.headers["content-type"], path
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert page.headers["cache-control"] == "no-cache"
    assert client.get("/app/assets/missing.js").status_code == 404
    assert client.get("/runs/not-a-uuid").json()["error"]["code"] == "invalid_input"
    assert "/app/{path}" not in client.get("/openapi.json").text


def test_built_files_are_served_with_their_type_and_kept_by_the_browser(client, dist):  # noqa: F811
    script = client.get("/app/assets/index-abc123.js")
    assert script.text == "export {}" and "javascript" in script.headers["content-type"]
    assert "immutable" in script.headers["cache-control"]
    assert script.headers["x-content-type-options"] == "nosniff"


def test_the_root_leads_to_the_dashboard(client, dist):  # noqa: F811
    for path in ("/", "/app"):
        moved = client.get(path, follow_redirects=False)
        assert (moved.status_code, moved.headers["location"]) == (307, "/app/")


@pytest.mark.parametrize(
    "path",
    [
        "/app/%2e%2e/secret.txt",
        "/app/assets/%2e%2e/%2e%2e/secret.txt",
        "/app/..%2fsecret.txt",
        "/app/..%5csecret.txt",
        "/app/%2e%2e%5c%2e%2e%5csecret.txt",
        "/app/C:%5cWindows%5cwin.ini",
        "/app//etc/passwd.txt",
        "/app/bad%00name.txt",
    ],
)
def test_path_tricks_cannot_leave_the_static_folder(client, dist, path):  # noqa: F811
    r = client.get(path)
    assert r.status_code == 404 and "private" not in r.text


def test_api_runs_without_a_built_app(db, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "frontend_dist", tmp_path / "nothing")
    c = TestClient(create_app())
    r = c.get("/app/")
    assert r.status_code == 503 and "npm run build" in r.json()["error"]["message"]
    assert c.get("/health").status_code == 200
