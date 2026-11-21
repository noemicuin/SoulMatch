"""Client-safe serializers (allowlist based).

Bots are exposed only as display name, age, bio, avatar and interests.
Matches are exposed without Conversation_State. Hidden persona data
(archetype, personality, speaking style, agentic_directive, script_bank,
likes_back, persona_id) is never included.
"""
from typing import Any, Optional

from app.models import Match, User

BOT_PUBLIC_FIELDS = ("display_name", "age", "bio", "avatar", "interests")


def serialize_bot(bot: User) -> dict[str, Any]:
    """Public view of a bot. The `id` is the internal row id used for swipes."""
    return {
        "id": bot.id,
        "display_name": bot.display_name,
        "age": bot.age,
        "bio": bot.bio,
        "avatar": bot.avatar,
        "interests": list(bot.interests or []),
    }


def serialize_match(match: Match, bot: Optional[User] = None) -> dict[str, Any]:
    """Public view of a match: no mood, interest level, turn count, ghosted,
    money_requested or last_user_message_at."""
    data: dict[str, Any] = {
        "id": match.id,
        "status": match.status,
        "matched_at": match.matched_at.isoformat() if match.matched_at else None,
    }
    if bot is not None:
        data["bot"] = serialize_bot(bot)
    return data
