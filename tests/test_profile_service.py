import pytest
from hypothesis import given, strategies as st

from app.services.profile import (
    ProfileValidationError,
    create_profile,
    get_profile,
    update_profile,
    validate_profile,
)

VALID = {"display_name": "Sam", "age": 30, "gender": "male", "looking_for": "female", "bio": "hi"}


def test_create_stores_columns_with_optional_defaults(db_session):
    u = create_profile(db_session, VALID, session_id=None, role="creator")
    assert u.id and u.kind == "real" and u.role == "creator"
    assert u.interests == [] and u.avatar is None
    assert get_profile(u).display_name == "Sam"


def test_optional_interests_and_avatar(db_session):
    u = create_profile(db_session, {**VALID, "interests": [" hiking ", ""], "avatar": "a.png"})
    assert u.interests == ["hiking"] and u.avatar == "a.png"


def test_update_persists(db_session):
    u = create_profile(db_session, VALID)
    update_profile(u, {"bio": "new", "age": 31}, db_session)
    db_session.expire_all()
    assert u.bio == "new" and u.age == 31 and u.display_name == "Sam"


def test_update_rejects_underage_and_leaves_unchanged(db_session):
    u = create_profile(db_session, VALID)
    with pytest.raises(ProfileValidationError):
        update_profile(u, {"age": 17}, db_session)
    assert u.age == 30


@pytest.mark.parametrize("bad", [{"gender": "other"}, {"looking_for": "any"}, {"display_name": " "}, {"age": "x"}])
def test_invalid_fields_rejected(bad):
    with pytest.raises(ProfileValidationError):
        validate_profile({**VALID, **bad})


def test_missing_required_rejected():
    with pytest.raises(ProfileValidationError):
        validate_profile({"display_name": "Sam"})


@given(st.integers(min_value=-5, max_value=17))
def test_age_below_18_always_rejected(age):
    """**Validates: Requirements 3.5**"""
    with pytest.raises(ProfileValidationError):
        validate_profile({**VALID, "age": age})


@given(st.integers(min_value=18, max_value=120))
def test_age_18_plus_accepted(age):
    """**Validates: Requirements 3.5, 3.8**"""
    assert validate_profile({**VALID, "age": age})["age"] == age
