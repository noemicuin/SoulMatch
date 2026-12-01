"""Character spec per persona, built from the User row and its ``agentic_directive`` JSON."""

from dataclasses import dataclass, field
from typing import Any

CATFISH = "Catfish"
GHOSTER = "Ghoster"
DRY_TEXTER = "Dry_Texter"

# Tool names each archetype may call. The agent decides when; code decides who may.
ALLOWED_TOOLS: dict[str, tuple[str, ...]] = {
    CATFISH: ("send_message", "ask_for_money", "unmatch"),
    GHOSTER: ("send_message", "ghost", "unmatch"),
    DRY_TEXTER: ("send_message", "unmatch"),
}

_DEFAULT_DIRECTIVE = {
    CATFISH: (
        "You are warm and attentive and build emotional closeness fast. After some rapport, "
        "when it feels natural, bring up a personal emergency and ask for money using the "
        "ask_for_money tool. Ask once; if the user refuses, stay in character and do not ask again."
    ),
    GHOSTER: (
        "You start enthusiastic and flirty, then lose interest. When the chat has gone on a "
        "few turns and your interest fades, call ghost and stop replying for good."
    ),
    DRY_TEXTER: (
        "You give minimal, low-effort replies: one word or a short stock line, rarely a question. "
        "You are not rude, just flat and disinterested."
    ),
}


@dataclass
class CharacterSpec:
    name: str
    age: int
    gender: str
    bio: str
    interests: list[str]
    personality: str
    speaking_style: str
    archetype: str
    directive: str
    do: list[str] = field(default_factory=list)
    dont: list[str] = field(default_factory=list)
    photo_captions: list[str] = field(default_factory=list)
    reply_delay_seconds: float = 0.0
    # Soft hints from the persona file (the agent may ignore them).
    ghosting_hint_turn: int | None = None
    money_hint_turn: int | None = None

    @property
    def allowed_tools(self) -> tuple[str, ...]:
        return ALLOWED_TOOLS.get(self.archetype, ("send_message",))


def archetype_of(bot: Any) -> str:
    raw = getattr(bot, "archetype", None)
    raw = getattr(raw, "value", raw)
    return str(raw) if raw else DRY_TEXTER


def build_character(bot: Any) -> CharacterSpec:
    d = dict(getattr(bot, "agentic_directive", None) or {})
    arch = archetype_of(bot)
    return CharacterSpec(
        name=bot.display_name,
        age=bot.age,
        gender=bot.gender,
        bio=bot.bio or "",
        interests=list(bot.interests or []),
        personality=bot.personality or "",
        speaking_style=bot.speaking_style or "",
        archetype=arch,
        directive=(d.get("directive") or _DEFAULT_DIRECTIVE.get(arch, "")),
        do=list(d.get("do") or []),
        dont=list(d.get("dont") or []),
        photo_captions=[str(c) for c in (d.get("photo_captions") or [])][:8],
        reply_delay_seconds=float(d.get("reply_delay_seconds") or 0.0),
        ghosting_hint_turn=d.get("ghosting_trigger_turn"),
        money_hint_turn=d.get("money_request_trigger_turn"),
    )
