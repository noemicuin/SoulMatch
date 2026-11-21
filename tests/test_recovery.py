from datetime import timedelta
from sqlmodel import select
from app.models import Message
from app.services import bot_chat
from tests.test_bot_chat import make


def _bot_msgs(db, m):
    return db.exec(select(Message).where(Message.match_id == m.id, Message.sender_id == m.bot_id)).all()


def _lose_reply(db, m):
    """Simulate a lost decision: drop bot replies/moments after the user message."""
    for x in db.exec(select(Message).where(Message.match_id == m.id)).all():
        if x.sender_id != m.user_id:
            db.delete(x)
    db.commit()


def test_money_moment_not_before_its_message(db_session):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 100, "trigger_turn": 1})
    bot_chat.on_match(m, db_session)
    bot_chat.handle_user_message(m, "hello there?", db_session)
    ev = db_session.exec(select(Message).where(Message.channel == "event")).all()
    ask = [x for x in _bot_msgs(db_session, m) if x.text in ("need $", "pls $")]
    if ev:
        assert ev[0].created_at == ask[0].created_at


def test_recover_stores_reply_once(db_session):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 100})
    bot_chat.on_match(m, db_session)
    bot_chat.handle_user_message(m, "hello there?", db_session)
    _lose_reply(db_session, m)
    assert len(bot_chat.recover_overdue(m, db_session)) == 1
    assert bot_chat.recover_overdue(m, db_session) == []
    assert len(_bot_msgs(db_session, m)) == 1


def test_recover_noop_when_reply_pending(db_session):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 100})
    bot_chat.on_match(m, db_session)
    bot_chat.handle_user_message(m, "hello there?", db_session)
    n = len(_bot_msgs(db_session, m))
    assert bot_chat.recover_overdue(m, db_session) == []
    assert len(_bot_msgs(db_session, m)) == n
