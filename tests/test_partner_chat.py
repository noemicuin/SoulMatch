import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

import app.models as models
from app.models import Match, Message, Session, User
from app.routers import partner
from app.services.auth import COOKIE_NAME, sign_user_id


def _user(db, name, session_id, kind="real"):
    u = User(display_name=name, age=25, gender="f", looking_for="m", kind=kind, session_id=session_id)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def world(engine, monkeypatch):
    monkeypatch.setattr(models, "_engine", engine)
    with DBSession(engine) as db:
        s = Session(join_code="AAAA", status="active")
        solo = Session(join_code="BBBB", status="open")
        db.add(s)
        db.add(solo)
        db.commit()
        a, b = _user(db, "a", s.id), _user(db, "b", s.id)
        lone = _user(db, "lone", solo.id)
        bot = _user(db, "bot", None, kind="bot")
        m_a = Match(session_id=s.id, user_id=a.id, bot_id=bot.id, status="matched")
        m_b = Match(session_id=s.id, user_id=b.id, bot_id=bot.id, status="matched")
        db.add(m_a)
        db.add(m_b)
        db.commit()
        ids = dict(a=a.id, b=b.id, lone=lone.id, m_a=m_a.id, m_b=m_b.id, s=s.id)
    app = FastAPI()
    app.include_router(partner.router)
    # Entering the client context keeps one portal/event loop for all connections.
    with TestClient(app) as shared:
        app._shared_client = shared
        yield app, ids, engine


class _As:
    """One shared TestClient (one event loop) acting as different users via cookie headers."""

    def __init__(self, client, uid):
        self.client, self.headers = client, {"cookie": f"{COOKIE_NAME}={sign_user_id(uid)}"}

    def websocket_connect(self, url):
        return self.client.websocket_connect(url, headers=self.headers)

    def get(self, url):
        return self.client.get(url, headers=self.headers)

    def post(self, url, json):
        return self.client.post(url, json=json, headers=self.headers)


def _client(app, uid):
    return _As(app._shared_client, uid)


def test_ws_delivers_only_to_other_user_and_stores(world):
    app, ids, engine = world
    ca, cb = _client(app, ids["a"]), _client(app, ids["b"])
    with ca.websocket_connect("/ws/partner") as wa, cb.websocket_connect("/ws/partner") as wb:
        wa.send_json({"text": "  hi  "})
        got = wb.receive_json()
        assert got["text"] == "hi" and got["sender_id"] == ids["a"]
    with DBSession(engine) as db:
        rows = db.exec(select(Message)).all()
        assert len(rows) == 1 and rows[0].channel == "partner" and rows[0].session_id == ids["s"]
    hist = cb.get("/partner/history").json()["messages"]
    assert [m["text"] for m in hist] == ["hi"]


@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
def test_ws_rejects_bad_text(world, text):
    app, ids, engine = world
    with _client(app, ids["a"]).websocket_connect("/ws/partner") as wa:
        wa.send_json({"text": text})
        assert wa.receive_json()["type"] == "error"
    with DBSession(engine) as db:
        assert db.exec(select(Message)).all() == []


def test_ws_rejects_when_session_not_full(world):
    app, ids, engine = world
    with _client(app, ids["lone"]).websocket_connect("/ws/partner") as w:
        w.send_json({"text": "hello?"})
        assert w.receive_json()["type"] == "error"
    with DBSession(engine) as db:
        assert db.exec(select(Message)).all() == []


def test_ws_requires_cookie(world):
    app, _, _ = world
    with pytest.raises(Exception):
        with TestClient(app).websocket_connect("/ws/partner"):
            pass


def test_share_excerpt(world):
    app, ids, engine = world
    ca = _client(app, ids["a"])
    with _client(app, ids["b"]).websocket_connect("/ws/partner") as wb:
        r = ca.post("/partner/share-excerpt", json={"match_id": ids["m_a"], "text": "look"})
        assert r.status_code == 200 and r.json()["is_shared_excerpt"] is True
        assert wb.receive_json()["is_shared_excerpt"] is True
    r = ca.post("/partner/share-excerpt", json={"match_id": ids["m_b"], "text": "nope"})
    assert r.status_code == 403
    assert ca.post("/partner/share-excerpt", json={"match_id": ids["m_a"], "text": " "}).status_code == 400
    with DBSession(engine) as db:
        assert len(db.exec(select(Message)).all()) == 1
