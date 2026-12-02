import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.main import create_app
from app.models import User
from app.services import matchmaking
from app.services.auth import get_db

PROFILE = {"display_name": "Ann", "age": 28, "gender": "female", "looking_for": "male"}
PROFILE_B = {"display_name": "Bob", "age": 30, "gender": "male", "looking_for": "female"}


@pytest.fixture
def make_client(engine, monkeypatch):
    monkeypatch.setattr(matchmaking.bot_chat, "on_match", lambda match, **kw: None, raising=False)
    app = create_app()

    def override():
        with DBSession(engine) as s:
            yield s

    app.dependency_overrides[get_db] = override

    def factory():
        return TestClient(app)  # no context manager: lifespan/seeding not run

    return factory


@pytest.fixture
def bots(engine):
    ids = []
    with DBSession(engine) as s:
        for name, likes in (("Liker", True), ("Cold", False)):
            b = User(
                kind="bot", display_name=name, age=27, gender="male", looking_for="female",
                bio="hi", interests=["a"], archetype="catfish", personality="secret",
                likes_back=likes, script_bank={"opener": ["x"]},
            )
            s.add(b)
            s.commit()
            s.refresh(b)
            ids.append(b.id)
    return ids


def test_create_join_and_errors(make_client):
    a, b, c = make_client(), make_client(), make_client()
    r = a.post("/sessions", json=PROFILE)
    assert r.status_code == 201 and "soulmatch_uid" in a.cookies
    code = r.json()["join_code"]
    assert r.json()["status"] == "open"

    assert b.post("/sessions/join", json={"join_code": "ZZZZZZ", "profile": PROFILE_B}).status_code == 404
    r = b.post("/sessions/join", json={"join_code": code.lower(), "profile": PROFILE_B})
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert c.post("/sessions/join", json={"join_code": code, "profile": PROFILE_B}).status_code == 409
    assert c.post("/sessions", json={**PROFILE, "age": 17}).status_code == 422


def test_profile_get_put(make_client):
    a = make_client()
    assert a.get("/profile").status_code == 401
    a.post("/sessions", json=PROFILE)
    assert a.get("/profile").json()["display_name"] == "Ann"
    assert a.put("/profile", json={"bio": "new"}).json()["bio"] == "new"
    assert a.put("/profile", json={"age": 10}).status_code == 422
    assert a.get("/profile").json()["age"] == 28


def test_feed_swipe_matches(make_client, bots):
    a, b = make_client(), make_client()
    code = a.post("/sessions", json=PROFILE).json()["join_code"]
    b.post("/sessions/join", json={"join_code": code, "profile": PROFILE_B})
    # Ann looks for male bots that look for female; Ben (her partner) is in the deck too
    cards = a.get("/feed").json()["cards"]
    assert len(cards) == 3  # two fitting bots + the partner
    names = {c["display_name"] for c in cards}
    assert PROFILE_B["display_name"] in names
    for card in cards:
        assert set(card) == {"id", "display_name", "age", "bio", "avatar", "interests", "photos"}
    liker, cold = bots
    ben = next(c["id"] for c in cards if c["display_name"] == PROFILE_B["display_name"])

    r = a.post("/swipes", json={"bot_id": cold, "direction": "like"}).json()
    assert r == {"matched": False}
    assert a.post("/swipes", json={"bot_id": cold, "direction": "like"}).status_code == 400
    assert a.post("/swipes", json={"bot_id": liker, "direction": "bad"}).status_code == 400
    assert a.post("/swipes", json={"bot_id": 9999, "direction": "like"}).status_code == 404

    r = a.post("/swipes", json={"bot_id": liker, "direction": "like"}).json()
    assert r["matched"] is True
    assert "likes_back" not in str(r) and "archetype" not in str(r) and "turn_count" not in str(r)

    # The partner card is still in the deck; liking them alone does not match.
    assert len(a.get("/feed").json()["cards"]) == 1
    assert len(a.get("/matches").json()["matches"]) == 1
    r = a.post("/swipes", json={"bot_id": ben, "direction": "like"}).json()
    assert r["matched"] is False

    # Ben likes Ann back: a mutual match, on both sides.
    b_cards = b.get("/feed").json()["cards"]
    ann_card = next(c for c in b_cards if c["display_name"] == PROFILE["display_name"])
    r = b.post("/swipes", json={"bot_id": ann_card["id"], "direction": "like"}).json()
    assert r["matched"] is True
    assert len(a.get("/matches").json()["matches"]) == 2
    assert len(b.get("/matches").json()["matches"]) == 1
    assert len(a.get("/feed").json()["cards"]) == 0
    assert make_client().get("/feed").status_code == 401
