"""Recovery: onboarded without entering the partner's join code, transfer later from /welcome."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, Message, Session, User
from app.routers import pages
from app.services import matchmaking, session as session_service
from app.services.auth import COOKIE_NAME, get_db, read_user_id
from app.services.session import SessionError

FORM = {
    "display_name": "Sam", "age": "30", "gender": "female", "looking_for": "male",
    "bio": "hi", "interests": "", "confirm_18": "1", "confirm_ai": "1",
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


def _create_a(client):
    r = client.post("/onboarding", data={**FORM, "mode": "create"})
    assert r.status_code == 303
    return r.cookies


def _create_b_session(engine):
    profile = dict(FORM, display_name="Ben", gender="male", looking_for="female")
    with DBSession(engine) as s:
        sess, user = session_service.create_session(
            {**profile, "age": 30, "interests": []}, db=s
        )
    return sess.join_code, user.id


def _a_user(engine, cookies):
    with DBSession(engine) as s:
        return s.get(User, read_user_id(cookies.get(COOKIE_NAME)))


def test_transfer_keeps_profile_and_drops_stale_matches(engine, client):
    a_cookies = _create_a(client)
    a = _a_user(engine, a_cookies)
    b_code, b_id = _create_b_session(engine)
    # A swiped a bot while waiting: that data goes with the abandoned session.
    with DBSession(engine) as s:
        bot = User(kind="bot", display_name="botx", age=25, gender="male",
                   looking_for="female", likes_back=True, persona_id="botx")
        s.add(bot)
        s.commit()
        s.refresh(bot)
        matchmaking.swipe(a, bot, "like", db=s)

    r = client.post("/welcome/join", data={"join_code": b_code}, cookies=a_cookies)
    assert r.status_code == 303 and r.headers["location"] == "/browse"

    with DBSession(engine) as s:
        moved = s.get(User, a.id)  # same row: cookie still valid, profile kept
        b = s.get(User, b_id)
        assert moved.session_id == b.session_id
        assert moved.role == "partner"
        assert moved.display_name == FORM["display_name"]
        assert s.get(Session, moved.session_id).status == "active"
        assert s.get(Session, a.session_id) is None  # the empty session is gone
        assert not list(s.exec(select(Match)).all())
        assert not list(s.exec(select(Message)).all())


def test_transfer_rejected_when_partner_already_joined(engine, client):
    a_cookies = _create_a(client)
    a = _a_user(engine, a_cookies)
    with DBSession(engine) as s:
        session_service.join_session(
            s.get(Session, a.session_id).join_code,
            {**FORM, "display_name": "Pat", "age": 30, "interests": []}, db=s,
        )
    r = client.post("/welcome/join", data={"join_code": "ABC234"}, cookies=a_cookies)
    assert r.status_code == 303 and "error=" in r.headers["location"]
    with DBSession(engine) as s:
        assert s.get(User, a.id).session_id == a.session_id


def test_transfer_rejects_own_code_bad_code_and_full(engine, client):
    a_cookies = _create_a(client)
    a = _a_user(engine, a_cookies)
    b_code, b_id = _create_b_session(engine)
    with DBSession(engine) as s:
        own_code = s.get(Session, a.session_id).join_code

    for bad in (own_code, "NOPE99"):
        r = client.post("/welcome/join", data={"join_code": bad}, cookies=a_cookies)
        assert r.status_code == 303 and "error=" in r.headers["location"]

    # Fill B's session: no room, transfer refused.
    with DBSession(engine) as s:
        session_service.join_session(
            b_code, {**FORM, "display_name": "Pat", "age": 30, "interests": []}, db=s
        )
    r = client.post("/welcome/join", data={"join_code": b_code}, cookies=a_cookies)
    assert r.status_code == 303 and "error=" in r.headers["location"]

    with DBSession(engine) as s:
        assert s.get(User, a.id) is not None
        assert s.get(User, a.id).session_id == a.session_id
