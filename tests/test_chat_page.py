"""Chat page shell tests (task 3.7)."""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from app.models import Match, Message, User
from app.routers import pages
from app.services import matchmaking
from app.services.auth import get_db
from tests.test_pages import FORM, _bot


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


def _match(client, engine):
    client.post("/onboarding", data=FORM)
    bot = _bot(engine, "Yes", True)
    client.post("/browse/swipe", data={"bot_id": bot, "direction": "like"})
    with DBSession(engine) as s:
        m = s.query(Match).one()
        return m.id, m.bot_id, m.user_id


def test_chat_renders_history_filters_future_and_marks_ghosted(client, engine):
    mid, bot_id, uid = _match(client, engine)
    now = datetime.now(timezone.utc)
    with DBSession(engine) as s:
        s.add(Message(channel="bot", sender_id=bot_id, match_id=mid, text="<i>hi</i>", created_at=now - timedelta(minutes=3)))
        s.add(Message(channel="bot", sender_id=uid, match_id=mid, text="before", created_at=now - timedelta(minutes=2)))
        s.add(Message(channel="event", match_id=mid, text="You've been ghosted.", moment_type="ghosted", created_at=now - timedelta(minutes=1)))
        s.add(Message(channel="bot", sender_id=uid, match_id=mid, text="hello?", created_at=now - timedelta(seconds=30)))
        s.add(Message(channel="bot", sender_id=bot_id, match_id=mid, text="FUTURE", created_at=now + timedelta(hours=1)))
        s.commit()
    r = client.get(f"/chat/{mid}")
    assert r.status_code == 200
    t = r.text
    assert "&lt;i&gt;hi&lt;/i&gt;" in t and "FUTURE" not in t
    assert 'class="moment"' in t and 'data-moment-type="ghosted"' in t
    assert t.count('data-status="read"') == 1 and ">Read<" in t
    for el in ("message-list", "chat-input", "typing-indicator", "share-form", "chat-form"):
        assert f'id="{el}"' in t


def test_chat_access_control(client, engine):
    mid, _, _ = _match(client, engine)
    assert client.get("/chat/9999").status_code == 404
    other = TestClient(client.app, follow_redirects=False)
    other.post("/onboarding", data={**FORM, "display_name": "Other"})
    assert other.get(f"/chat/{mid}").status_code == 403
    anon = TestClient(client.app, follow_redirects=False)
    assert anon.get(f"/chat/{mid}").status_code == 303
