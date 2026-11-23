import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel

from app.models import Match, Message, Session, User


def test_exactly_five_tables(engine):
    assert set(SQLModel.metadata.tables) == {"user", "match", "message", "session", "agent_run"}


def test_join_code_unique(db_session):
    db_session.add(Session(join_code="ABC123"))
    db_session.commit()
    db_session.add(Session(join_code="ABC123"))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_persona_id_unique_for_bots_nullable_for_users(db_session):
    db_session.add_all([
        User(display_name="U1", age=30, gender="female", looking_for="male"),
        User(display_name="U2", age=31, gender="male", looking_for="female"),
        User(kind="bot", display_name="B1", age=28, gender="male", looking_for="female", persona_id="p1"),
    ])
    db_session.commit()
    db_session.add(User(kind="bot", display_name="B2", age=28, gender="male", looking_for="female", persona_id="p1"))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_match_user_bot_unique_and_bot_json_roundtrip(db_session):
    s = Session(join_code="XYZ789")
    db_session.add(s)
    db_session.commit()
    u = User(display_name="U", age=30, gender="f", looking_for="m", session_id=s.id, role="creator")
    b = User(
        kind="bot", display_name="B", age=28, gender="m", looking_for="f", likes_back=True,
        archetype="catfish", agentic_directive={"ghost_turn": 3}, script_bank={"opener": ["hi"]},
    )
    db_session.add_all([u, b])
    db_session.commit()
    db_session.refresh(b)
    assert b.script_bank == {"opener": ["hi"]} and b.agentic_directive == {"ghost_turn": 3}
    assert u.script_bank is None and u.interests == []

    db_session.add(Match(session_id=s.id, user_id=u.id, bot_id=b.id))
    db_session.commit()
    db_session.add(Match(session_id=s.id, user_id=u.id, bot_id=b.id))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    m = Message(channel="event", text="ghosted", moment_type="ghosted", match_id=1)
    db_session.add(m)
    db_session.commit()
    assert m.sender_id is None and m.is_shared_excerpt is False
