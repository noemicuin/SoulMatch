"""End-to-end MVP smoke test: onboarding -> join -> swipe -> chat -> partner chat."""
import pytest
from fastapi.testclient import TestClient

from app.services.auth import COOKIE_NAME


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("REPLY_MODE", "scripted")
    monkeypatch.setenv("DEFAULT_SPEED_MULTIPLIER", "100000")
    from app import config

    config.get_settings.cache_clear()
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


def _form(name, gender, looking_for, **extra):
    data = {
        "display_name": name, "age": "28", "gender": gender, "looking_for": looking_for,
        "bio": "Hello there", "interests": "hiking, music", "confirm_18": "1", "confirm_ai": "1",
    }
    data.update(extra)
    return data


def test_mvp_flow(client):
    # A creates a session
    r = client.post("/onboarding", data=_form("Alex", "male", "female"), follow_redirects=False)
    assert r.status_code == 303, r.text
    cookie_a = r.cookies.get(COOKIE_NAME)
    assert cookie_a
    client.cookies.clear()
    welcome = client.get("/welcome", cookies={COOKIE_NAME: cookie_a})
    assert welcome.status_code == 200
    from sqlmodel import Session as DB, select
    from app.models import Session, get_engine

    with DB(get_engine()) as db:
        code = db.exec(select(Session)).first().join_code
    assert code

    # B joins
    r = client.post(
        "/onboarding",
        data=_form("Blake", "female", "male", mode="join", join_code=code),
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    cookie_b = r.cookies.get(COOKIE_NAME)
    assert cookie_b and cookie_b != cookie_a
    client.cookies.clear()
    ca, cb = {COOKIE_NAME: cookie_a}, {COOKIE_NAME: cookie_b}

    # A swipes until a match
    assert client.get("/browse", cookies=ca).status_code == 200
    match_id = None
    for _ in range(30):
        cards = client.get("/feed", cookies=ca).json()["cards"]
        if not cards:
            break
        res = client.post(
            "/browse/swipe", data={"bot_id": cards[0]["id"], "direction": "like"}, cookies=ca
        )
        assert res.status_code == 200
        matches = client.get("/matches", cookies=ca).json()["matches"]
        if matches:
            match_id = matches[0]["id"]
            break
    assert match_id is not None, "no match after swiping the whole feed"

    assert client.get(f"/chat/{match_id}", cookies=ca).status_code == 200

    # Bot chat: send a message, receive a bot reply
    client.cookies.set(COOKIE_NAME, cookie_a)
    with client.websocket_connect(f"/ws/bot-chat/{match_id}") as ws:
        ws.send_json({"text": "Hi, how is your day?"})
        got = None
        for _ in range(10):
            msg = ws.receive_json()
            if msg.get("type") == "message":
                got = msg
                break
        assert got and got["text"]

    # The partners can swipe on each other; liking both ways makes a couple match.
    client.cookies.clear()
    from app.models import User
    with DB(get_engine()) as s:
        alex = s.exec(select(User).where(User.kind == "real", User.display_name == "Alex")).one()
        blake = s.exec(select(User).where(User.kind == "real", User.display_name == "Blake")).one()
        alex_id, blake_id = alex.id, blake.id
    b_feed = client.get("/feed", params={"limit": 50}, cookies=cb).json()["cards"]
    assert alex_id in [c["id"] for c in b_feed]  # Blake sees Alex in the deck
    client.post("/swipes", json={"bot_id": blake_id, "direction": "like"}, cookies=ca)  # may already be liked
    r = client.post("/swipes", json={"bot_id": alex_id, "direction": "like"}, cookies=cb)
    assert r.status_code == 200 and r.json()["matched"] is True
