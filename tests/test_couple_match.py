"""Couple match: the two real users can swipe on each other and chat (no schema change)."""
import pytest

from app.models import Match, Message, Session, User
from app.services import couple, matchmaking
from app.services.couple import CoupleMatchError
from app.services.matchmaking import SwipeError


def _profile(name, gender, looking_for):
    return dict(display_name=name, age=30, gender=gender, looking_for=looking_for, bio="hi", interests=[])


def _setup_couple(db):
    sess = Session(join_code="ABC234", status="active")
    db.add(sess)
    db.commit()
    db.refresh(sess)
    a = User(kind="real", session_id=sess.id, role="creator", **_profile("Ana", "female", "male"))
    b = User(kind="real", session_id=sess.id, role="partner", **_profile("Ben", "male", "female"))
    db.add(a)
    db.add(b)
    db.commit()
    db.refresh(a)
    db.refresh(b)
    return sess, a, b


def _bot(db, name):
    b = User(kind="bot", display_name=name, age=25, gender="male", looking_for="female",
             likes_back=True, persona_id=name)
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


def test_partner_in_feed_regardless_of_gender(db_session):
    _, a, b = _setup_couple(db_session)
    # Ana looks for men; Ben is a man, so also fine. Make it the hard case:
    a.looking_for = "female"  # Ana would never see Ben by the gender filter
    db_session.add(a)
    db_session.commit()
    feed = matchmaking.get_feed(a, 100, db=db_session)
    assert b.id in [u.id for u in feed]
    # Ben sees Ana the same way.
    b.looking_for = "male"  # Ben looks for men, Ana is a woman
    db_session.add(b)
    db_session.commit()
    feed_b = matchmaking.get_feed(b, 100, db=db_session)
    assert a.id in [u.id for u in feed_b]


def test_partner_leaves_feed_once_swiped(db_session):
    _, a, b = _setup_couple(db_session)
    matchmaking.swipe(a, b, "like", db=db_session)
    feed = matchmaking.get_feed(a, 100, db=db_session)
    assert b.id not in [u.id for u in feed]


def test_like_requires_both_sides(db_session):
    _, a, b = _setup_couple(db_session)
    r = matchmaking.swipe(a, b, "like", db=db_session)
    assert not r.matched and r.match.status == "liked"
    # No rows flipped; B has no match yet.
    assert couple.match_row(db_session, b.id, a.id) is None
    r2 = matchmaking.swipe(b, a, "like", db=db_session)
    assert r2.matched and r2.match.status == "matched"
    a_row = couple.match_row(db_session, a.id, b.id)
    b_row = couple.match_row(db_session, b.id, a.id)
    assert a_row.status == "matched" and a_row.matched_at is not None
    assert b_row.status == "matched"
    # Both chats open with the "It's a match!" moment.
    assert len(couple.couple_rows(db_session, a_row)) == 2  # one moment per side
    texts = [m.text for m in couple.couple_rows(db_session, b_row)]
    assert any("It's a match" in t for t in texts)


def test_pass_never_matches(db_session):
    _, a, b = _setup_couple(db_session)
    assert not matchmaking.swipe(a, b, "pass", db=db_session).matched
    r = matchmaking.swipe(b, a, "like", db=db_session)
    assert not r.matched and couple.match_row(db_session, b.id, a.id).status == "liked"


def test_repeat_partner_swipe_rejected(db_session):
    _, a, b = _setup_couple(db_session)
    matchmaking.swipe(a, b, "like", db=db_session)
    with pytest.raises(SwipeError):
        matchmaking.swipe(a, b, "like", db=db_session)


def test_foreign_real_user_rejected(db_session):
    _, a, b = _setup_couple(db_session)
    other_sess = Session(join_code="ZZZ999", status="active")
    db_session.add(other_sess)
    db_session.commit()
    db_session.refresh(other_sess)
    stranger = User(kind="real", session_id=other_sess.id, role="creator",
                    **_profile("Zoe", "female", "female"))
    db_session.add(stranger)
    db_session.commit()
    db_session.refresh(stranger)
    with pytest.raises((SwipeError, CoupleMatchError)):
        matchmaking.swipe(a, stranger, "like", db=db_session)
    with pytest.raises((SwipeError, CoupleMatchError)):
        matchmaking.swipe(a, a, "like", db=db_session)  # yourself


def test_bot_swipes_unchanged_alongside_partner(db_session, monkeypatch):
    _, a, b = _setup_couple(db_session)
    calls = []
    monkeypatch.setattr(matchmaking.bot_chat, "on_match", lambda m, **kw: calls.append(m.id))
    bot = _bot(db_session, "bot1")
    r = matchmaking.swipe(a, bot, "like", db=db_session)
    assert r.matched and calls == [r.match.id]


def test_couple_messages_merge_both_directions(db_session):
    _, a, b = _setup_couple(db_session)
    matchmaking.swipe(a, b, "like", db=db_session)
    matchmaking.swipe(b, a, "like", db=db_session)
    a_row = couple.match_row(db_session, a.id, b.id)
    b_row = couple.match_row(db_session, b.id, a.id)
    couple.store_message(db_session, a, a_row, "hi from ana")
    couple.store_message(db_session, b, b_row, "hi from ben")
    seen_by_a = [m.text for m in couple.couple_rows(db_session, a_row) if m.channel == couple.COUPLE_CHANNEL]
    seen_by_b = [m.text for m in couple.couple_rows(db_session, b_row) if m.channel == couple.COUPLE_CHANNEL]
    assert seen_by_a == seen_by_b == ["hi from ana", "hi from ben"]
    # Perspective: Ana sees her own as "user", Ben's as "partner".
    rows = couple.couple_rows(db_session, a_row)
    ser = [couple.serialize_couple_message(m, a.id) for m in rows if m.channel == couple.COUPLE_CHANNEL]
    assert [s["from"] for s in ser] == ["user", "partner"]


def test_couple_text_validation(db_session):
    _, a, b = _setup_couple(db_session)
    with pytest.raises(CoupleMatchError):
        couple.clean_text("")
    with pytest.raises(CoupleMatchError):
        couple.clean_text("x" * 501)
    assert couple.clean_text("  hello  ") == "hello"
