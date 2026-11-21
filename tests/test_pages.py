"""Page tests for onboarding, feed, match screen, and matches list (task 3.6)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.models import User
from app.routers import pages
from app.services import matchmaking
from app.services.auth import get_db

FORM = {
    "mode": "create", "display_name": "Sam", "age": "30", "gender": "male",
    "looking_for": "female", "bio": "hi <b>there</b>", "interests": "hiking, tea",
    "confirm_18": "1", "confirm_ai": "1",
}


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setattr(matchmaking.bot_chat, "on_match", lambda match, **kw: None)
    app = FastAPI()
    app.include_router(pages.router)

    def _db():
        with DBSession(engine) as s:
            yield s

    app.dependency_overrides[get_db] = _db
    return TestClient(app, follow_redirects=False)


def _bot(engine, name, likes_back):
    with DBSession(engine) as s:
        s.add(User(kind="bot", display_name=name, age=28, gender="female", looking_for="male",
                   bio="<script>x</script>", interests=["art"], likes_back=likes_back,
                   persona_id=name.lower(), archetype="Dry_Texter"))
        s.commit()
        return s.query(User).filter(User.display_name == name).one().id


def test_no_cookie_redirects_to_onboarding(client):
    for path in ("/", "/browse", "/my-matches", "/welcome"):
        r = client.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/onboarding"


def test_onboarding_requires_confirmations(client):
    for missing in ("confirm_18", "confirm_ai"):
        data = {k: v for k, v in FORM.items() if k != missing}
        r = client.post("/onboarding", data=data)
        assert r.status_code == 422
        assert "soulmatch_uid" not in r.cookies


def test_onboarding_rejects_underage(client):
    r = client.post("/onboarding", data={**FORM, "age": "17"})
    assert r.status_code == 422


def test_onboarding_shows_join_code(client):
    r = client.post("/onboarding", data=FORM)
    assert r.status_code == 303 and r.headers["location"] == "/welcome"
    page = client.get("/welcome")
    assert page.status_code == 200 and 'class="join-code"' in page.text


def test_swipe_flow_match_and_no_match(client, engine):
    client.post("/onboarding", data=FORM)
    yes = _bot(engine, "Yes", True)
    no = _bot(engine, "No", False)
    browse = client.get("/browse")
    assert browse.status_code == 200 and "&lt;script&gt;" in browse.text

    r = client.post("/browse/swipe", data={"bot_id": no, "direction": "like"})
    assert "It's a match!" not in r.text and "match" not in r.text.lower().replace("matches", "")

    r = client.post("/browse/swipe", data={"bot_id": yes, "direction": "like"})
    assert "It's a match!" in r.text and "/chat/" in r.text

    listing = client.get("/my-matches")
    assert "Yes" in listing.text and "/chat/" in listing.text
