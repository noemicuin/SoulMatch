"""App wiring smoke test (task 5.2): routers mounted, nav links, pages respond."""
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import WebSocketRoute

import app.config as config


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    config.get_settings.cache_clear()
    import app.models as models

    monkeypatch.setattr(models, "_engine", None)
    from app.main import create_app

    application = create_app()
    with TestClient(application, follow_redirects=False) as c:
        c.fastapi_app = application
        yield c
    if models._engine is not None:
        models._engine.dispose()
    config.get_settings.cache_clear()


def test_all_routes_mounted_without_conflicts(client):
    routes = []
    for r in client.fastapi_app.routes:
        routes.extend(r.original_router.routes if hasattr(r, "original_router") else [r])
    http = [(m, r.path) for r in routes if isinstance(r, APIRoute) for m in r.methods]
    assert len(http) == len(set(http)), "duplicate method+path"
    paths = {p for _, p in http}
    for p in ["/sessions", "/sessions/join", "/profile", "/feed", "/swipes", "/matches",
              "/matches/{match_id}/messages", "/", "/onboarding", "/welcome", "/browse",
              "/browse/swipe", "/my-matches", "/chat/{match_id}", "/couple/share-excerpt"]:
        assert p in paths, p
    ws = {r.path for r in routes if isinstance(r, WebSocketRoute)}
    assert {"/ws/couple-chat/{match_id}", "/ws/bot-chat/{match_id}"} <= ws
    # The old partner chat is gone.
    assert "/partner" not in paths and "/ws/partner" not in ws


def test_pages_respond_and_nav_links(client):
    for path in ["/", "/browse", "/my-matches", "/welcome"]:
        assert client.get(path).status_code in (200, 303), path
    assert client.get("/onboarding").status_code == 200

    r = client.post("/sessions", json={
        "display_name": "Ann", "age": 30, "gender": "female", "looking_for": "male",
        "bio": "hi", "interests": ["hiking", "film"], "avatar": "🙂",
    })
    assert r.status_code == 201, r.text
    for path in ["/", "/welcome", "/browse", "/my-matches"]:
        resp = client.get(path)
        assert resp.status_code in (200, 303), (path, resp.status_code)
    page = client.get("/browse")
    assert page.status_code == 200
    for href in ['href="/browse"', 'href="/my-matches"', 'href="/welcome"']:
        assert href in page.text
    assert 'href="/partner"' not in page.text


def test_missing_router_is_hard_error(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "ROUTER_MODULES", ["does_not_exist"])
    with pytest.raises(ModuleNotFoundError):
        main.create_app()
