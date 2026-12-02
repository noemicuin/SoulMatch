"""Session service (owned by Dev A): create a couple Session and join it by code."""
import secrets
from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import delete as sa_delete
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session as DBSession
from sqlmodel import func, select

from app.config import get_settings
from app.models import Match, Message, Session, User, get_engine
from app.services.profile import GENDERS, LOOKING_FOR

JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no ambiguous 0/O/1/I
JOIN_CODE_LENGTH = 6
MAX_REAL_USERS = 2
VALID_GENDERS = GENDERS


class SessionError(ValueError):
    """Rejected request; carries a user-facing message. No data was changed."""


class JoinCodeNotFound(SessionError):
    pass


class SessionFull(SessionError):
    pass


def _generate_code() -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


def normalize_code(join_code: str) -> str:
    return (join_code or "").strip().upper()


def _build_user(profile: dict, session_id: int, role: str) -> User:
    gender = profile.get("gender")
    if gender not in VALID_GENDERS:
        raise SessionError("Gender must be 'male' or 'female'.")
    looking_for = profile.get("looking_for")
    if looking_for not in LOOKING_FOR:
        raise SessionError("Looking-for must be 'male', 'female' or 'everyone'.")
    age = profile.get("age")
    if not isinstance(age, int) or isinstance(age, bool) or age < 18:
        raise SessionError("You must be 18 or older.")
    name = (profile.get("display_name") or "").strip()
    if not name:
        raise SessionError("Display name is required.")
    return User(
        kind="real",
        display_name=name,
        age=age,
        gender=gender,
        looking_for=looking_for,
        bio=profile.get("bio") or "",
        interests=list(profile.get("interests") or []),
        avatar=profile.get("avatar"),
        session_id=session_id,
        role=role,
    )


@contextmanager
def _db(db: Optional[DBSession]) -> Iterator[DBSession]:
    if db is not None:
        yield db
    else:
        with DBSession(get_engine(), expire_on_commit=False) as own:
            yield own


def _validate(profile: dict) -> None:
    _build_user(profile, 0, "creator")  # raises SessionError on bad input


def create_session(profile: dict, db: Optional[DBSession] = None) -> tuple[Session, User]:
    """Create an open Session with a unique Join_Code and register the creator."""
    _validate(profile)
    with _db(db) as s:
        session = None
        for _ in range(20):
            code = _generate_code()
            if s.exec(select(Session).where(Session.join_code == code)).first():
                continue
            session = Session(
                join_code=code,
                status="open",
                speed_multiplier=get_settings().default_speed_multiplier,
            )
            s.add(session)
            try:
                s.flush()
            except IntegrityError:
                s.rollback()
                session = None
                continue
            break
        if session is None:
            raise SessionError("Could not generate a join code. Try again.")
        user = _build_user(profile, session.id, "creator")
        s.add(user)
        s.commit()
        s.refresh(session)
        s.refresh(user)
        return session, user


def join_session(join_code: str, profile: dict, db: Optional[DBSession] = None) -> tuple[Session, User]:
    """Register the second real user as partner and activate the Session.

    Raises JoinCodeNotFound or SessionFull without changing stored data.
    """
    _validate(profile)
    with _db(db) as s:
        session = s.exec(select(Session).where(Session.join_code == normalize_code(join_code))).first()
        if session is None:
            raise JoinCodeNotFound("No session matches that join code.")
        count = s.exec(
            select(func.count()).select_from(User).where(User.session_id == session.id, User.kind == "real")
        ).one()
        if count >= MAX_REAL_USERS:
            raise SessionFull("That session already has two people.")
        user = _build_user(profile, session.id, "partner")
        s.add(user)
        if count + 1 == MAX_REAL_USERS:
            session.status = "active"
            s.add(session)
        s.commit()
        s.refresh(session)
        s.refresh(user)
        return session, user


def transfer_user(user_id: int, join_code: str, db: Optional[DBSession] = None) -> tuple[Session, User]:
    """Move an already-onboarded user (alone in an open session) into their partner's.

    The recovery path for "onboarded without entering the partner's join code":
    keeps the user and their profile, drops the empty session and any bot
    matches made while waiting, and activates the partner's session.
    """
    with _db(db) as s:
        user = s.get(User, user_id)
        if user is None or user.kind != "real":
            raise SessionError("Not signed in.")
        if user.session_id is None:
            raise SessionError("You are not in a session.")
        old = s.get(Session, user.session_id)
        if old is None:
            raise SessionError("You are not in a session.")
        count = s.exec(
            select(func.count()).select_from(User)
            .where(User.session_id == old.id, User.kind == "real")
        ).one()
        if count > 1 or old.status != "open":
            raise SessionError(
                "Your partner has already joined this session, so it cannot be left."
            )
        target = s.exec(
            select(Session).where(Session.join_code == normalize_code(join_code))
        ).first()
        if target is None:
            raise JoinCodeNotFound("No session matches that join code.")
        if target.id == old.id:
            raise SessionError(
                "That is your own session's code. Share it with your partner instead."
            )
        target_count = s.exec(
            select(func.count()).select_from(User)
            .where(User.session_id == target.id, User.kind == "real")
        ).one()
        if target_count >= MAX_REAL_USERS:
            raise SessionFull("That session already has two people.")

        # Swipes made in the abandoned session go with it.
        match_ids = select(Match.id).where(Match.user_id == user.id)
        s.execute(sa_delete(Message).where(Message.match_id.in_(match_ids)))
        s.execute(sa_delete(Match).where(Match.user_id == user.id))

        user.session_id = target.id
        user.role = "partner"
        target.status = "active"
        s.add(user)
        s.add(target)
        s.delete(old)
        s.commit()
        s.refresh(target)
        s.refresh(user)
        return target, user
