"""Matchmaking service (owned by Dev A): gender-only feed, instant swipe, matches."""
import logging
import random
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, User, get_engine
from app.services import bot_chat

logger = logging.getLogger(__name__)

DIRECTIONS = ("like", "pass")


class SwipeError(ValueError):
    """Rejected swipe; carries a user-facing message. No data was changed."""


@dataclass
class SwipeResult:
    matched: bool
    match: Match | None = None


@contextmanager
def _db(db: Optional[DBSession]) -> Iterator[DBSession]:
    if db is not None:
        yield db
    else:
        with DBSession(get_engine(), expire_on_commit=False) as own:
            yield own


def get_feed(user: User, limit: int, db: Optional[DBSession] = None) -> list[User]:
    """Bot users that fit `user` by gender in both directions, excluding Bots with an
    existing Match, in a stable shuffle seeded from user ID and Session ID.

    Once the partner has joined, their real profile is shuffled into the deck too
    (regardless of the gender filter). Passing on the partner is never final: they
    come back to the top of the deck after a few more swipes."""
    if limit <= 0:
        return []
    with _db(db) as s:
        swiped_ids = list(
            s.exec(select(Match.bot_id).where(Match.user_id == user.id)).all()
        )
        from app.services.profile import EVERYONE

        # The bot must be a gender the user wants (any, for "everyone"), and the bot must
        # want the user's gender (or everyone).
        wants_bot = True if user.looking_for == EVERYONE else (User.gender == user.looking_for)
        bot_wants_user = (User.looking_for == user.gender) | (User.looking_for == EVERYONE)
        candidates = list(
            s.exec(
                select(User)
                .where(
                    User.kind == "bot",
                    wants_bot,
                    bot_wants_user,
                    User.id.not_in(swiped_ids),
                )
                .order_by(User.id)
            ).all()
        )
        from app.services import couple as couple_service

        partner = couple_service.partner_of(s, user)
        partner_state = (
            couple_service.partner_in_deck(s, user, partner, bots_left=len(candidates))
            if partner is not None else None
        )
        if partner_state == "new":
            candidates.append(partner)
    random.Random(f"{user.id}:{user.session_id}").shuffle(candidates)
    if partner_state == "again":
        candidates.insert(0, partner)
    return candidates[:limit]


def swipe(user: User, target: User, direction: str, db: Optional[DBSession] = None) -> SwipeResult:
    """Record a swipe ("like" or "pass"). When a like creates a `matched` Match with a
    Bot, this calls `bot_chat.on_match(match)` in the same request. A swipe on the
    real partner goes through `couple.record_swipe` (mutual match) instead.
    Repeat swipes are rejected."""
    if direction not in DIRECTIONS:
        raise SwipeError("Direction must be 'like' or 'pass'.")
    if target is None or target.id is None:
        raise SwipeError("Unknown profile.")
    if target.kind == "real":
        from app.services import couple as couple_service

        try:
            match, matched = couple_service.record_swipe(user, target, direction, db=db)
        except couple_service.CoupleMatchError as exc:
            raise SwipeError(str(exc))
        if not matched and match.status == "liked":
            # Pending the partner's like: no match screen, no bot opener.
            return SwipeResult(matched=False, match=match)
        return SwipeResult(matched=matched, match=match)
    if target.kind != "bot":
        raise SwipeError("Unknown profile.")
    bot = target
    with _db(db) as s:
        existing = s.exec(
            select(Match).where(Match.user_id == user.id, Match.bot_id == bot.id)
        ).first()
        if existing is not None:
            raise SwipeError("You have already swiped on this profile.")

        now = datetime.now(timezone.utc)
        match = Match(
            session_id=user.session_id,
            user_id=user.id,
            bot_id=bot.id,
            status="passed",
            swiped_at=now,
        )
        if direction == "like":
            if bot.likes_back:
                match.status = "matched"
                match.matched_at = now
            else:
                match.status = "liked"
        s.add(match)
        try:
            s.commit()
        except IntegrityError:
            s.rollback()
            raise SwipeError("You have already swiped on this profile.")
        s.refresh(match)

        if match.status == "matched":
            try:
                bot_chat.on_match(match, db=s)
            except NotImplementedError:
                logger.warning("bot_chat.on_match not implemented yet; match %s has no opener", match.id)
            return SwipeResult(matched=True, match=match)
        return SwipeResult(matched=False, match=match)


def get_matches(user: User, db: Optional[DBSession] = None, include_unmatched: bool = False) -> list[Match]:
    """Matches with status `matched` owned by `user` (plus `unmatched` ones when asked)."""
    statuses = ["matched", "unmatched"] if include_unmatched else ["matched"]
    with _db(db) as s:
        return list(
            s.exec(
                select(Match)
                .where(Match.user_id == user.id, Match.status.in_(statuses))
                .order_by(Match.matched_at, Match.id)
            ).all()
        )
