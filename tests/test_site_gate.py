"""Site-wide password gate: pages, static files, photos and WebSockets need the gate cookie."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import config
from app.services import gate


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SITE_PASSWORD", "open-sesame")
    config.get_settings.cache_clear()
    gate._failures.clear()
    from app.main import create_app

    with TestClient(create_app(), follow_redirects=False) as c:
        yield c
    gate._failures.clear()


def test_pages_redirect_to_login_and_keep_the_target(client):
    r = client.get("/browse?x=1")
    assert r.status_code == 303 and r.headers["location"] == "/gate-login?next=%2Fbrowse%3Fx%3D1"


def test_static_files_and_photos_are_gated(client):
    assert client.get("/static/css/app.css").status_code == 303
    assert client.get("/static/avatars/julian/1.jpg").status_code == 303


def test_post_without_cookie_is_401_and_healthz_stays_open(client):
    assert client.post("/browse/swipe", data={}).status_code == 401
    assert client.get("/healthz").json() == {"ok": True}
    assert client.get("/gate-login").status_code == 200


def test_websocket_is_refused_without_cookie(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/couple-chat/1"):
            pass
    assert exc.value.code == 4401


def test_wrong_password_is_rejected(client):
    r = client.post("/gate-login", data={"password": "nope", "next": "/"})
    assert r.status_code == 401 and "Wrong password" in r.text and gate.GATE_COOKIE not in r.cookies


def test_right_password_opens_the_site(client):
    r = client.post("/gate-login", data={"password": "open-sesame", "next": "/browse"})
    assert r.status_code == 303 and r.headers["location"] == "/browse"
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/onboarding").status_code == 200


def test_next_cannot_leave_the_site(client):
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example"):
        r = client.post("/gate-login", data={"password": "open-sesame", "next": bad})
        assert r.headers["location"] == "/"


def test_lockout_after_repeated_failures(client):
    for _ in range(gate.MAX_FAILURES):
        assert client.post("/gate-login", data={"password": "bad"}).status_code == 401
    r = client.post("/gate-login", data={"password": "open-sesame"})
    assert r.status_code == 429


def test_changing_the_password_invalidates_old_cookies(client, monkeypatch):
    client.post("/gate-login", data={"password": "open-sesame"})
    assert client.get("/onboarding").status_code == 200
    monkeypatch.setenv("SITE_PASSWORD", "different")
    config.get_settings.cache_clear()
    assert client.get("/onboarding").status_code == 303


def test_gate_is_off_without_a_password(monkeypatch):
    monkeypatch.delenv("SITE_PASSWORD", raising=False)
    config.get_settings.cache_clear()
    from app.main import create_app

    with TestClient(create_app(), follow_redirects=False) as c:
        assert c.get("/onboarding").status_code == 200


def test_require_password_fails_startup_when_missing(monkeypatch):
    monkeypatch.setenv("REQUIRE_SITE_PASSWORD", "true")
    monkeypatch.delenv("SITE_PASSWORD", raising=False)
    config.get_settings.cache_clear()
    with pytest.raises(config.ConfigError):
        config.get_settings()
