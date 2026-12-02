"""Couple match: the two real users of a Session can swipe on each other.

A "partner match" is a Match row whose ``bot_id`` points at the other real user
(no schema change: the target is a User row with kind "real" in the same Session).
Liking a partner never matches instantly: the Match stays "liked" until the
partner also likes, then both rows become "matched" together (mutual match).

Conversation: Message rows with channel "couple", stored on the *sender's*
Match row. Each side's history merges both rows, so both people see one chat.
"""
import logging
from datetime import datetime, timezone
from typing import Iterator, Optional

from contextlib import contextmanager
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, Message, User, get_engine

logger = logging.getLogger(__name__)

COUPLE_CHANNEL = "couple"
MAX_MESSAGE_CHARS = 500
# A passed partner comes back into the deck after this many other swipes.
PARTNER_REAPPEAR_AFTER = 3


class CoupleMatchError(ValueError):
    """Rejected request; carries a user-facing message. Nothing was changed."""


@contextmanager
def _db(db: Optional[DBSession]) -> Iterator[DBSession]:
    if db is not None:
        yield db
    else:
        with DBSession(get_engine(), expire_on_commit=False) as own:
            yield own


def partner_of(db: DBSession, user: User) -> Optional[User]:
    """The other real user in `user`'s Session, or None (not joined yet)."""
    if user.session_id is None:
        return None
    others = db.exec(
        select(User).where(
            User.session_id == user.session_id,
            User.kind == "real",
            User.id != user.id,
        )
    ).all()
    return others[0] if others else None


def is_partner_match(db: DBSession, match: Match) -> bool:
    """True when the Match target (bot_id) is a real user: a couple match."""
    target = db.get(User, match.bot_id)
    return target is not None and target.kind == "real"


def partner_target(db: DBSession, match: Match) -> Optional[User]:
    """The other person of a couple match, or None for bot matches."""
    target = db.get(User, match.bot_id)
    if target is not None and target.kind == "real":
        return target
    return None


def match_row(db: DBSession, user_id: int, partner_id: int) -> Optional[Match]:
    return db.exec(
        select(Match).where(Match.user_id == user_id, Match.bot_id == partner_id)
    ).first()


def sibling_row(db: DBSession, match: Match) -> Optional[Match]:
    """The partner's mirror row (their Match toward this user)."""
    return db.exec(
        select(Match).where(Match.user_id == match.bot_id, Match.bot_id == match.user_id)
    ).first()


def validate_partner_target(user: User, target: User) -> None:
    if target is None or target.kind != "real":
        raise CoupleMatchError("Unknown profile.")
    if target.id == user.id:
        raise CoupleMatchError("That is you.")
    if target.session_id is None or target.session_id != user.session_id:
        raise CoupleMatchError("That profile is not your partner.")


def record_swipe(
    user: User, partner: User, direction: str, db: Optional[DBSession] = None
) -> tuple[Match, bool]:
    """Swipe on the partner. Returns (the user's Match row, matched?).

    A like stays "liked" unless the partner already liked, in which case both
    rows flip to "matched" (mutual) and a "You matched!" Moment is stored on
    each side so both chats open with it.
    A pass is never final: the partner returns to the deck (see ``partner_in_deck``)
    and the user can swipe again, which updates the same row.
    """
    with _db(db) as s:
        validate_partner_target(user, partner)
        mine = match_row(s, user.id, partner.id)
        if mine is not None and mine.status != "passed":
            raise CoupleMatchError("You have already swiped on this profile.")
        now = datetime.now(timezone.utc)
        if mine is None:
            mine = Match(session_id=user.session_id, user_id=user.id, bot_id=partner.id)
        mine.status = "passed" if direction == "pass" else "liked"
        mine.swiped_at = now
        s.add(mine)
        s.commit()
        s.refresh(mine)

        if direction != "like" or mine.status != "liked":
            return mine, False

        theirs = match_row(s, partner.id, user.id)
        if theirs is None or theirs.status != "liked":
            return mine, False

        # Mutual: both rows match, and both chats get the Moment.
        mine.status = "matched"
        mine.matched_at = now
        theirs.status = "matched"
        theirs.matched_at = now
        s.add(mine)
        s.add(theirs)
        _matched_moment(s, mine, user, partner)
        _matched_moment(s, theirs, partner, user)
        s.commit()
        s.refresh(mine)
        return mine, True


def partner_in_deck(db: DBSession, user: User, partner: User, bots_left: int) -> Optional[str]:
    """Whether the partner belongs in ``user``'s deck: "new" (never swiped), "again" (passed,
    and back after PARTNER_REAPPEAR_AFTER other swipes or when no bots are left), or None
    (liked and waiting, matched, or passed too recently)."""
    row = match_row(db, user.id, partner.id)
    if row is None:
        return "new"
    if row.status != "passed":
        return None
    if bots_left == 0:
        return "again"
    passed_at = row.swiped_at if row.swiped_at.tzinfo else row.swiped_at.replace(tzinfo=timezone.utc)
    since = 0
    for swiped_at in db.exec(
        select(Match.swiped_at).where(Match.user_id == user.id, Match.bot_id != partner.id)
    ).all():
        when = swiped_at if swiped_at.tzinfo else swiped_at.replace(tzinfo=timezone.utc)
        if when > passed_at:
            since += 1
    return "again" if since >= PARTNER_REAPPEAR_AFTER else None


def _matched_moment(s: DBSession, match: Match, owner: User, other: User) -> None:
    s.add(
        Message(
            channel="event",
            match_id=match.id,
            session_id=match.session_id,
            sender_id=None,
            moment_type="matched",
            text=f"You and {other.display_name} liked each other. It's a match!",
        )
    )


def couple_rows(db: DBSession, match: Match) -> list[Message]:
    """Both directions' couple messages, plus this side's own event messages (each
    side has its own "It's a match!" notice), oldest first."""
    ids = [match.id]
    sibling = sibling_row(db, match)
    if sibling is not None:
        ids.append(sibling.id)
    now = datetime.now(timezone.utc)
    return list(
        db.exec(
            select(Message)
            .where(
                Message.created_at <= now,
                (Message.match_id.in_(ids) & (Message.channel == COUPLE_CHANNEL))
                | ((Message.match_id == match.id) & (Message.channel == "event")),
            )
            .order_by(Message.created_at, Message.id)
        ).all()
    )


def serialize_couple_message(m: Message, viewer_id: int) -> dict:
    if m.channel == "event":
        return {
            "id": m.id,
            "from": "event",
            "text": m.text,
            "moment_type": m.moment_type,
            "created_at": m.created_at.isoformat(),
            "status": None,
        }
    return {
        "id": m.id,
        "from": "user" if m.sender_id == viewer_id else "partner",
        "sender_id": m.sender_id,
        "text": m.text,
        "created_at": m.created_at.isoformat(),
        "status": None,
        "is_shared_excerpt": bool(m.is_shared_excerpt),
    }


def clean_text(text: object) -> str:
    if not isinstance(text, str):
        raise CoupleMatchError("Message must be text.")
    text = text.strip()
    if not text:
        raise CoupleMatchError("Message cannot be empty.")
    if len(text) > MAX_MESSAGE_CHARS:
        raise CoupleMatchError(f"Message must be at most {MAX_MESSAGE_CHARS} characters.")
    return text


def store_message(
    db: DBSession, user: User, match: Match, text: str, is_shared_excerpt: bool = False
) -> Message:
    """Store a couple message on the sender's Match row."""
    msg = Message(
        channel=COUPLE_CHANNEL,
        sender_id=user.id,
        match_id=match.id,
        session_id=user.session_id,
        text=text,
        is_shared_excerpt=is_shared_excerpt,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def share_excerpt(db: DBSession, user: User, source_match_id: int, text: object) -> tuple[Message, Match]:
    """Post an excerpt of one of the user's bot chats into their chat with their partner.

    Needs a mutual match with the partner. Returns (the stored message, the user's partner Match).
    """
    source = db.get(Match, source_match_id)
    if source is None or source.user_id != user.id or partner_target(db, source) is not None:
        raise CoupleMatchError("That chat does not belong to you.")
    excerpt = clean_text(text)
    partner = partner_of(db, user)
    mine = match_row(db, user.id, partner.id) if partner is not None else None
    if mine is None or mine.status != "matched":
        raise CoupleMatchError("Match with your partner in Browse first, then you can share excerpts with them.")
    bot = db.get(User, source.bot_id)
    name = bot.display_name if bot is not None else "a match"
    msg = store_message(db, user, mine, f"From my chat with {name}: \u201c{excerpt}\u201d", is_shared_excerpt=True)
    return msg, mine
