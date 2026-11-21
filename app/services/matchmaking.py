"""Matchmaking service (owned by Dev A): gender-only feed, instant swipe, matches."""
from dataclasses import dataclass

from app.models import Match, User
from app.services import bot_chat


@dataclass
class SwipeResult:
    matched: bool
    match: Match | None = None


def get_feed(user: User, limit: int) -> list[User]:
    """Bot users that fit `user` by gender in both directions, excluding Bots with an
    existing Match, in a stable shuffle seeded from user ID and Session ID."""
    raise NotImplementedError


def swipe(user: User, bot: User, direction: str) -> SwipeResult:
    """Record a swipe ("like" or "pass"). When a like creates a `matched` Match, this
    MUST call `bot_chat.on_match(match)` in the same request. Repeat swipes are rejected."""
    raise NotImplementedError


def get_matches(user: User) -> list[Match]:
    """Matches with status `matched` owned by `user`."""
    raise NotImplementedError
