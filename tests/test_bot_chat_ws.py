import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

import app.models as models
from app.models import Match, Session, User
from app.routers import bot_chat_ws
from app.services.auth import COOKIE_NAME, sign_user_id

BANK = {
    "opener": ["hey you"],
    "warm_reply": ["w1", "w2"],
    "enthusiastic_reply": ["e1", "e2"],
    "money_ask": ["need $"],
    "one_word_or_stock": ["k"],
    "fallback": ["hm"],
}


def _bot(db, archetype, directive, pid):
    b = User(kind="bot", display_name="b" + pid, age=30, gender="f", looking_for="m", persona_id=pid,
             archetype=archetype, agentic_directive=directive, script_bank=BANK)
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@pytest.fixture
def world(engine, monkeypatch):
    monkeypatch.setattr(models, "_engine", engine)
    with DBSession(engine) as db:
        s = Session(join_code="AAAA", status="active", speed_multiplier=10.0)
        db.add(s)
        db.commit()
        u1 = User(display_name="u1", age=30, gender="m", looking_for="f", session_id=s.id)
        u2 = User(display_name="u2", age=30, gender="m", looking_for="f", session_id=s.id)
        db.add(u1)
        db.add(u2)
        db.commit()
        fast = _bot(db, "Dry_Texter", {"reply_delay_seconds": 0}, "fast")
        slow = _bot(db, "Dry_Texter", {"reply_delay_seconds": 100}, "slow")
        ghost = _bot(db, "Ghoster", {"reply_delay_seconds": 0, "ghosting_trigger_turn": 1}, "gh")
        ids = {}
        for name, bot in (("fast", fast), ("slow", slow), ("ghost", ghost)):
            m = Match(session_id=s.id, user_id=u1.id, bot_id=bot.id, status="matched")
            db.add(m)
            db.commit()
            ids[name] = m.id
        other = Match(session_id=s.id, user_id=u2.id, bot_id=fast.id, status="matched")
        db.add(other)
        db.commit()
        ids.update(other=other.id, u1=u1.id, u2=u2.id)
    app = FastAPI()
    app.include_router(bot_chat_ws.router)
    with TestClient(app) as client:
        yield client, ids


def _h(uid):
    return {"cookie": f"{COOKIE_NAME}={sign_user_id(uid)}"}


def test_message_gets_typing_then_reply_and_history(world):
    client, ids = world
    h = _h(ids["u1"])
    with client.websocket_connect(f"/ws/bot-chat/{ids['fast']}", headers=h) as ws:
        ws.send_json({"text": "  hello there?  "})
        assert ws.receive_json()["type"] == "typing"
        got = ws.receive_json()
        assert got["type"] == "message" and got["text"] == "k"
    msgs = client.get(f"/matches/{ids['fast']}/messages", headers=h).json()["messages"]
    assert [(m["from"], m["text"]) for m in msgs] == [("user", "hello there?"), ("bot", "k")]


def test_history_hides_pending_bot_reply(world):
    client, ids = world
    h = _h(ids["u1"])
    with client.websocket_connect(f"/ws/bot-chat/{ids['slow']}", headers=h) as ws:
        ws.send_json({"text": "hi"})
        assert ws.receive_json()["type"] == "typing"
    msgs = client.get(f"/matches/{ids['slow']}/messages", headers=h).json()["messages"]
    assert [m["from"] for m in msgs] == ["user"]


def test_ghosted_delivers_read_markers_and_moment(world):
    client, ids = world
    h = _h(ids["u1"])
    with client.websocket_connect(f"/ws/bot-chat/{ids['ghost']}", headers=h) as ws:
        ws.send_json({"text": "hi"})
        types = {ws.receive_json()["type"] for _ in range(3)}
    assert types == {"delivered", "read", "moment"}
    body = client.get(f"/matches/{ids['ghost']}/messages", headers=h).json()
    assert body["ghosted"] is True
    assert [m["moment_type"] for m in body["messages"] if m["channel"] == "event"] == ["ghosted"]


@pytest.mark.parametrize("text", ["", "   ", "x" * 501, 5])
def test_invalid_messages_rejected(world, text):
    client, ids = world
    with client.websocket_connect(f"/ws/bot-chat/{ids['fast']}", headers=_h(ids["u1"])) as ws:
        ws.send_json({"text": text})
        assert ws.receive_json()["type"] == "error"
    assert client.get(f"/matches/{ids['fast']}/messages", headers=_h(ids["u1"])).json()["messages"] == []


def test_non_owner_and_unauthenticated_rejected(world):
    client, ids = world
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/bot-chat/{ids['other']}", headers=_h(ids["u1"])):
            pass
    assert e.value.code == 4403
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/ws/bot-chat/{ids['fast']}"):
            pass
    assert e.value.code == 4401
    assert client.get(f"/matches/{ids['other']}/messages", headers=_h(ids["u1"])).status_code == 403
    assert client.get(f"/matches/{ids['fast']}/messages").status_code == 401
