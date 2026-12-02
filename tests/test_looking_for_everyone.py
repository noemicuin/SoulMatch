"""Looking for "everyone" (bi): validation, feed, and the onboarding form."""

import pytest

from app.models import User
from app.services import matchmaking
from app.services.profile import ProfileValidationError, validate_profile

BASE = {"display_name": "Sam", "age": 30, "gender": "female"}


def test_everyone_is_a_valid_preference_but_not_a_gender():
    assert validate_profile({**BASE, "looking_for": "Everyone"})["looking_for"] == "everyone"
    with pytest.raises(ProfileValidationError):
        validate_profile({**BASE, "gender": "everyone", "looking_for": "male"})
    with pytest.raises(ProfileValidationError):
        validate_profile({**BASE, "looking_for": "robots"})


def _bot(db, name, gender, looking_for):
    b = User(kind="bot", display_name=name, age=28, gender=gender, looking_for=looking_for,
             persona_id=name, likes_back=False)
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@pytest.mark.parametrize(
    "looking_for, expected",
    [
        ("male", {"m_for_f"}),
        ("female", {"f_for_f"}),
        ("everyone", {"m_for_f", "f_for_f"}),
    ],
)
def test_feed_for_each_preference(db_session, looking_for, expected):
    _bot(db_session, "m_for_f", "male", "female")
    _bot(db_session, "m_for_m", "male", "male")
    _bot(db_session, "f_for_f", "female", "female")
    _bot(db_session, "f_for_m", "female", "male")
    user = User(kind="real", display_name="Sam", age=30, gender="female", looking_for=looking_for)
    db_session.add(user)
    db_session.commit()
    names = {b.display_name for b in matchmaking.get_feed(user, 50, db=db_session)}
    assert names == expected  # only bots who also want a woman


def test_bot_open_to_everyone_shows_for_any_gender(db_session):
    _bot(db_session, "open", "male", "everyone")
    user = User(kind="real", display_name="Sam", age=30, gender="male", looking_for="male")
    db_session.add(user)
    db_session.commit()
    assert [b.display_name for b in matchmaking.get_feed(user, 50, db=db_session)] == ["open"]


def test_onboarding_form_offers_everyone_and_hides_join_code_until_joining():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        page = c.get("/onboarding").text
        assert 'value="everyone"' in page and "Everyone (bi)" in page
        assert "only if joining" not in page
        assert 'id="join-code-field" hidden' in page
        joining = c.get("/onboarding", params={"mode": "join", "code": "ABC123"}).text
        assert 'id="join-code-field" hidden' not in joining and 'value="ABC123"' in joining


def test_signing_up_as_bi_through_the_form_works():
    from fastapi.testclient import TestClient

    from app.main import create_app

    form = {"mode": "create", "display_name": "Bi", "age": "30", "gender": "female",
            "looking_for": "everyone", "bio": "", "interests": "", "confirm_18": "1", "confirm_ai": "1"}
    with TestClient(create_app(), follow_redirects=False) as c:
        r = c.post("/onboarding", data=form)
        assert r.status_code == 303 and r.headers["location"] == "/welcome"
        r = c.post("/sessions", json={"display_name": "Api", "age": 30, "gender": "male", "looking_for": "everyone"})
        assert r.status_code == 201, r.text
