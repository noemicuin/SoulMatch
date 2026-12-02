"""Client-safe serializers (allowlist based).

Bots are exposed only as display name, age, bio, avatar and interests.
Matches are exposed without Conversation_State. Hidden persona data
(archetype, personality, speaking style, agentic_directive, script_bank,
likes_back, persona_id) is never included.
"""
from pathlib import Path
from typing import Any, Optional

from app.models import Match, User

BOT_PUBLIC_FIELDS = ("display_name", "age", "bio", "avatar", "interests", "photos")
STATIC_DIR = Path(__file__).resolve().parent / "static"
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def list_photos(avatar: Optional[str]) -> list[str]:
    """Photo paths (relative to /static) for a bot. ``avatar`` is the first photo, for example
    ``avatars/julian/1.jpg``, and its folder holds the rest, in numeric order. The folder is named
    after the public display name, never the persona id, because the path is sent to browsers.
    An avatar that is not a file path (such as an emoji) has no photos. A real user's uploaded
    photo (``uploads/<name>.jpg``) is a single photo."""
    if not avatar or "/" not in avatar or Path(avatar).suffix.lower() not in PHOTO_SUFFIXES:
        return []
    from app.services import uploads

    if avatar.startswith(uploads.UPLOAD_PREFIX):  # a real user's uploaded photo
        stored = uploads.file_for(avatar)
        return [avatar] if stored is not None and stored.is_file() else []
    folder = STATIC_DIR / Path(avatar).parent
    files = [f for f in folder.glob("*") if f.suffix.lower() in PHOTO_SUFFIXES] if folder.is_dir() else []
    files.sort(key=lambda f: (0, int(f.stem)) if f.stem.isdigit() else (1, 0))
    return [f"{Path(avatar).parent.as_posix()}/{f.name}" for f in files] or (
        [avatar] if (STATIC_DIR / avatar).is_file() else []
    )


def serialize_bot(bot: User) -> dict[str, Any]:
    """Public view of a bot. The `id` is the internal row id used for swipes."""
    return {
        "id": bot.id,
        "display_name": bot.display_name,
        "age": bot.age,
        "bio": bot.bio,
        "avatar": bot.avatar,
        "interests": list(bot.interests or []),
        "photos": list_photos(bot.avatar),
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
