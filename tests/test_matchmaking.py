import pytest
from hypothesis import given, settings, strategies as st

from app.models import Match, Session, User
from app.services import matchmaking
from app.services.matchmaking import SwipeError


def _setup(db):
    sess = Session(join_code="ABC234", status="active")
    db.add(sess)
    db.commit()
    db.refresh(sess)
    user = User(kind="real", display_name="U", age=30, gender="male", looking_for="female",
                session_id=sess.id, role="creator")
    db.add(user)
    db.commit()
    db.refresh(user)
    return sess, user


def _bot(db, name, gender="female", looking_for="male", likes_back=True):
    b = User(kind="bot", display_name=name, age=25, gender=gender, looking_for=looking_for,
             likes_back=likes_back, persona_id=name)
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


def test_feed_filters_gender_both_ways_and_excludes_matched(db_session):
    _, user = _setup(db_session)
    ok1 = _bot(db_session, "a")
    ok2 = _bot(db_session, "b")
    _bot(db_session, "wrong_gender", gender="male")
    _bot(db_session, "not_into_user", looking_for="female")
    matchmaking.swipe(user, ok1, "pass", db=db_session)
    feed = matchmaking.get_feed(user, 10, db=db_session)
    assert [b.id for b in feed] == [ok2.id]


def test_feed_limit_and_stable_order(db_session):
    _, user = _setup(db_session)
    for i in range(8):
        _bot(db_session, f"b{i}")
    full = [b.id for b in matchmaking.get_feed(user, 100, db=db_session)]
    assert len(full) == 8
    assert full == [b.id for b in matchmaking.get_feed(user, 100, db=db_session)]
    assert [b.id for b in matchmaking.get_feed(user, 3, db=db_session)] == full[:3]


def test_swipe_outcomes(db_session, monkeypatch):
    _, user = _setup(db_session)
    calls = []
    monkeypatch.setattr(matchmaking.bot_chat, "on_match", lambda m: calls.append(m.id))
    p, l, m = _bot(db_session, "p"), _bot(db_session, "l", likes_back=False), _bot(db_session, "m")
    assert matchmaking.swipe(user, p, "pass", db=db_session).match.status == "passed"
    r = matchmaking.swipe(user, l, "like", db=db_session)
    assert not r.matched and r.match.status == "liked"
    assert calls == []
    r = matchmaking.swipe(user, m, "like", db=db_session)
    assert r.matched and r.match.status == "matched" and r.match.matched_at is not None
    assert calls == [r.match.id]
    assert [x.id for x in matchmaking.get_matches(user, db=db_session)] == [r.match.id]


def test_swipe_tolerates_unimplemented_on_match(db_session):
    _, user = _setup(db_session)
    r = matchmaking.swipe(user, _bot(db_session, "m"), "like", db=db_session)
    assert r.matched


def test_repeat_swipe_rejected_and_row_unchanged(db_session):
    _, user = _setup(db_session)
    b = _bot(db_session, "x", likes_back=True)
    matchmaking.swipe(user, b, "pass", db=db_session)
    with pytest.raises(SwipeError):
        matchmaking.swipe(user, b, "like", db=db_session)
    rows = db_session.query(Match).all()
    assert len(rows) == 1 and rows[0].status == "passed"


# Feature: couples-dating-app-simulator, Property 1: Deterministic like-back
# **Validates: Requirements 6.2, 6.3, 6.4, 6.10**
@settings(max_examples=100, deadline=None)
@given(likes_back=st.booleans())
def test_like_outcome_follows_likes_back(likes_back):
    from sqlalchemy.pool import StaticPool
    from sqlmodel import Session as DB, SQLModel, create_engine
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with DB(eng) as db:
        _, user = _setup(db)
        b = _bot(db, "pb", likes_back=likes_back)
        r = matchmaking.swipe(user, b, "like", db=db)
        assert r.matched is likes_back
        assert r.match.status == ("matched" if likes_back else "liked")
    eng.dispose()
