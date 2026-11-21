"""Partner chat page (task 3.9)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from app.models import Session, User
from app.routers import partner
from app.services.auth import COOKIE_NAME, get_db, sign_user_id


@pytest.fixture
def env(engine):
    app = FastAPI()
    app.include_router(partner.router)

    def _db():
        with DBSession(engine) as s:
            yield s

    app.dependency_overrides[get_db] = _db
    with DBSession(engine) as s:
        sess = Session(join_code="ABC123", status="open")
        s.add(sess)
        s.commit()
        s.refresh(sess)
        u = User(kind="real", display_name="Ann <b>", age=30, gender="female",
                 looking_for="male", bio="", interests=[], session_id=sess.id)
        s.add(u)
        s.commit()
        s.refresh(u)
        ids = (u.id, sess.id)
    with TestClient(app, follow_redirects=False) as c:
        yield c, engine, ids


def test_redirects_without_cookie(env):
    c, _, _ = env
    r = c.get("/partner")
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"


def test_page_shows_waiting_then_partner(env):
    c, engine, (uid, sid) = env
    c.cookies.set(COOKIE_NAME, sign_user_id(uid))
    r = c.get("/partner")
    assert r.status_code == 200
    assert 'data-partner-joined="false"' in r.text and "hasn't joined yet" in r.text
    assert "/static/js/partner.js" in r.text and "/static/css/partner.css" in r.text
    with DBSession(engine) as s:
        s.add(User(kind="real", display_name="Bo", age=31, gender="male",
                   looking_for="female", bio="", interests=[], session_id=sid))
        s.commit()
    r = c.get("/partner")
    assert 'data-partner-joined="true"' in r.text and "Chat with Bo" in r.text
