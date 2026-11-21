"""Directive Compiler: builds the LLM system prompt and message list for one bot reply.

Only ``bot``-channel history is ever used. Partner-channel and event messages are dropped.
Rule lists and trigger thresholds from the agentic directive are never put in the prompt;
only the per-turn tone is.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

HISTORY_LIMIT = 10
BOT_CHANNEL = "bot"
_PROFILE_FIELD_LIMIT = 200

STYLE_RULES = (
    "Reply like a real person texting: one to three short sentences, casual, no lists or headings.",
    "Stay in character at all times.",
    "Never say or hint that you are an AI, a bot, a language model or a simulation.",
    "Keep everything non-explicit and respectful; no sexual content.",
    "Reply only with the message text, with no quotation marks or speaker labels.",
)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _clip(value: Any, limit: int = _PROFILE_FIELD_LIMIT) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _interests(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        return _clip(value)
    return _clip(", ".join(str(v) for v in value))


def summarize_user_profile(profile: Any) -> str:
    """Short one-paragraph summary of the user's public profile fields."""
    if not profile:
        return ""
    parts = []
    for label, key in (("name", "display_name"), ("age", "age"), ("gender", "gender"), ("bio", "bio")):
        v = _get(profile, key)
        if v not in (None, ""):
            parts.append(f"{label}: {_clip(v)}")
    interests = _interests(_get(profile, "interests"))
    if interests:
        parts.append(f"interests: {interests}")
    return "; ".join(parts)


def build_system_prompt(persona: Any, tone: str, user_profile: Any = None) -> str:
    """Compile the system prompt from persona identity, personality, style, tone and user profile."""
    lines = [
        f"You are {_get(persona, 'display_name', 'someone')}, a person chatting with a match on a dating app.",
    ]
    identity = []
    if _get(persona, "age"):
        identity.append(f"age {_get(persona, 'age')}")
    if _get(persona, "gender"):
        identity.append(str(_get(persona, "gender")))
    if identity:
        lines.append("About you: " + ", ".join(identity) + ".")
    if _get(persona, "bio"):
        lines.append(f"Your bio: {_clip(_get(persona, 'bio'), 400)}")
    interests = _interests(_get(persona, "interests"))
    if interests:
        lines.append(f"Your interests: {interests}.")
    if _get(persona, "personality"):
        lines.append(f"Personality: {_clip(_get(persona, 'personality'), 400)}")
    if _get(persona, "speaking_style"):
        lines.append(f"Speaking style: {_clip(_get(persona, 'speaking_style'), 400)}")

    summary = summarize_user_profile(user_profile)
    if summary:
        lines.append(f"The person you are texting: {summary}.")

    if tone:
        lines.append(f"Tone for your next message: {tone}.")

    lines.append("Style:")
    lines.extend(f"- {r}" for r in STYLE_RULES)
    return "\n".join(lines)


def select_history(history: Iterable[Any], limit: int = HISTORY_LIMIT) -> list[Any]:
    """Last ``limit`` messages from the bot channel, oldest first. Other channels are dropped.

    A message without a ``channel`` is treated as not belonging to the bot channel.
    """
    bot_msgs = [m for m in history if _get(m, "channel") == BOT_CHANNEL and str(_get(m, "text", "")).strip()]
    return bot_msgs[-limit:]


def build_messages(history: Iterable[Any], bot_id: Any, user_message: str | None = None) -> list[dict]:
    """Chat messages (role/content) from bot-channel history; sender == bot_id maps to assistant.

    If ``user_message`` is given and is not already the final history entry, it is appended.
    """
    msgs = []
    for m in select_history(history):
        role = "assistant" if _get(m, "sender_id") == bot_id else "user"
        msgs.append({"role": role, "content": str(_get(m, "text")).strip()})
    if user_message and user_message.strip():
        text = user_message.strip()
        if not (msgs and msgs[-1]["role"] == "user" and msgs[-1]["content"] == text):
            msgs.append({"role": "user", "content": text})
    # Providers require the conversation to start with a user turn.
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def compile_prompt(
    persona: Any,
    tone: str,
    user_profile: Any,
    history: Iterable[Any],
    bot_id: Any,
    user_message: str | None = None,
) -> tuple[str, list[dict]]:
    """Return ``(system_prompt, messages)`` ready for ``LLMClient.complete``."""
    return (
        build_system_prompt(persona, tone, user_profile),
        build_messages(history, bot_id, user_message),
    )
