import pytest
from fastapi import Depends, FastAPI, Response
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlmodel import Session as DBSession, select

from app.models import Session, User
from app.services import auth
from app.services.session import JoinCodeNotFound, SessionError, SessionFull, create_session, join_session


def profile(name="A", gender="female", looking_for="male", age=25):
    return {"display_name": name, "age": age, "gender": gender, "looking_for": looking_for, "bio": "hi"}


def test_create_and_join(db_session):
    s, creator = create_session(profile(), db=db_session)
    assert s.status == "open" and creator.role == "creator" and s.speed_multiplier == 60.0
    s2, partner = join_session(s.join_code.lower(), profile("B", "male", "female"), db=db_session)
    assert s2.status == "active" and partner.role == "partner" and partner.session_id == s.id


def test_unknown_and_full_rejected_without_change(db_session):
    s, _ = create_session(profile(), db=db_session)
    join_session(s.join_code, profile("B"), db=db_session)
    with pytest.raises(SessionFull):
        join_session(s.join_code, profile("C"), db=db_session)
    with pytest.raises(JoinCodeNotFound):
        join_session("ZZZZZZ", profile("C"), db=db_session)
    assert len(db_session.exec(select(User)).all()) == 2


def test_bad_gender_rejected(db_session):
    with pytest.raises(SessionError):
        create_session(profile(gender="other"), db=db_session)
    assert db_session.exec(select(Session)).all() == []


@settings(max_examples=25, deadline=None)
@given(n=st.integers(min_value=2, max_value=15))
def test_join_codes_unique(n):
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel, create_engine

    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with DBSession(eng) as db:
        codes = [create_session(profile(), db=db)[0].join_code for _ in range(n)]
    assert len(set(codes)) == n


def test_cookie_roundtrip_and_tamper(engine):
    app = FastAPI()

    def _db():
        with DBSession(engine) as d:
            yield d

    app.dependency_overrides[auth.get_db] = _db
    with DBSession(engine) as d:
        _, user = create_session(profile(), db=d)
        uid = user.id

    @app.get("/login")
    def login(response: Response):
        auth.issue_cookie(response, uid)
        return {}

    @app.get("/me")
    def me(u: User = Depends(auth.current_user)):
        return {"id": u.id}

    c = TestClient(app)
    assert c.get("/me").status_code == 401
    c.get("/login")
    assert c.get("/me").json() == {"id": uid}
    c.cookies.clear()
    c.cookies.set(auth.COOKIE_NAME, "tampered")
    assert c.get("/me").status_code == 401
