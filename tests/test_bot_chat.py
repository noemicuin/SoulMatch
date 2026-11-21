import pytest
from sqlmodel import select

from app.models import Match, Message, Session as CoupleSession, User
from app.services import bot_chat

BANK = {
    "opener": ["hey you"],
    "warm_reply": ["w1", "w2", "w3"],
    "enthusiastic_reply": ["e1", "e2", "e3"],
    "money_ask": ["need $", "pls $"],
    "one_word_or_stock": ["k"],
    "fallback": ["hm"],
}


def make(db, archetype, directive):
    cs = CoupleSession(join_code="ABC", speed_multiplier=10.0)
    db.add(cs)
    db.commit()
    user = User(kind="real", display_name="u", age=30, gender="m", looking_for="f", session_id=cs.id)
    bot = User(kind="bot", display_name="b", age=30, gender="f", looking_for="m",
               persona_id="p1", archetype=archetype, agentic_directive=directive, script_bank=BANK)
    db.add(user)
    db.add(bot)
    db.commit()
    m = Match(session_id=cs.id, user_id=user.id, bot_id=bot.id, status="matched")
    db.add(m)
    db.commit()
    return m


def kinds(actions):
    return [a.kind for a in actions]


def test_on_match_inits_state_and_opener_once(db_session):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 100})
    acts = bot_chat.on_match(m, db_session)
    assert [a.text for a in acts] == ["hey you"]
    assert (m.turn_count, m.ghosted, m.money_requested) == (0, False, False)
    assert bot_chat.on_match(m, db_session) == []


def test_dry_texter_scaled_delay_and_future_created_at(db_session):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 100})
    bot_chat.on_match(m, db_session)
    acts = bot_chat.handle_user_message(m, "hello there?", db_session)
    assert kinds(acts) == ["typing", "message"]
    assert acts[1].text == "k" and acts[1].delay_seconds == pytest.approx(10.0)
    assert m.turn_count == 1 and m.last_user_message_at is not None


def test_ghoster_ghosts_once_and_never_replies_again(db_session):
    m = make(db_session, "Ghoster", {"reply_delay_seconds": 0, "ghosting_trigger_turn": 2})
    bot_chat.on_match(m, db_session)
    assert "message" in kinds(bot_chat.handle_user_message(m, "hi", db_session))
    acts = bot_chat.handle_user_message(m, "hello", db_session)
    assert kinds(acts) == ["delivered", "read", "moment"] and m.ghosted
    before = len(db_session.exec(select(Message)).all())
    acts = bot_chat.handle_user_message(m, "??", db_session)
    assert kinds(acts) == ["delivered", "read"]
    after = db_session.exec(select(Message)).all()
    assert len(after) == before + 1  # only the user message
    moments = [x for x in after if x.channel == "event"]
    assert len(moments) == 1 and moments[0].moment_type == "ghosted"


def test_catfish_money_ask_moment_once(db_session):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0, "money_request_trigger_turn": 2})
    bot_chat.on_match(m, db_session)
    bot_chat.handle_user_message(m, "hi", db_session)
    a2 = bot_chat.handle_user_message(m, "hey", db_session)
    assert "moment" in kinds(a2) and m.money_requested
    a3 = bot_chat.handle_user_message(m, "ok", db_session)
    assert "moment" not in kinds(a3) and "message" in kinds(a3)
    moments = [x for x in db_session.exec(select(Message)).all() if x.channel == "event"]
    assert [x.moment_type for x in moments] == ["money_requested"]
