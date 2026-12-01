"""Persona JSON format shared by the seeder, behavior director and reply generator.

``data/personas.json`` is an object ``{"personas": [Persona, ...]}``.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_LINE_LENGTH = 500
MIN_AGE = 18

SCRIPT_KEYS = (
    "opener",
    "warm_reply",
    "enthusiastic_reply",
    "money_ask",
    "one_word_or_stock",
    "fallback",
)


class Archetype(str, Enum):
    CATFISH = "Catfish"
    GHOSTER = "Ghoster"
    DRY_TEXTER = "Dry_Texter"


# Script_Bank keys each archetype must fill with at least one line (Req 4.9).
REQUIRED_SCRIPT_KEYS: Dict[Archetype, tuple] = {
    Archetype.CATFISH: ("opener", "warm_reply", "money_ask", "fallback"),
    Archetype.GHOSTER: ("opener", "enthusiastic_reply", "fallback"),
    Archetype.DRY_TEXTER: ("opener", "one_word_or_stock", "fallback"),
}


class ScriptBank(BaseModel):
    """Pre-written lines keyed by situation. Unused keys may be omitted or empty."""

    opener: List[str] = Field(default_factory=list)
    warm_reply: List[str] = Field(default_factory=list)
    enthusiastic_reply: List[str] = Field(default_factory=list)
    money_ask: List[str] = Field(default_factory=list)
    one_word_or_stock: List[str] = Field(default_factory=list)
    fallback: List[str] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("*")
    @classmethod
    def _lines_valid(cls, lines: List[str]) -> List[str]:
        cleaned = []
        for line in lines:
            line = line.strip()
            if not line:
                raise ValueError("script line is empty after trimming")
            if len(line) > MAX_LINE_LENGTH:
                raise ValueError(f"script line longer than {MAX_LINE_LENGTH} characters")
            cleaned.append(line)
        return cleaned


class AgenticDirective(BaseModel):
    """Behavior parameters for one persona. Turns count user messages (1-based)."""

    reply_delay_seconds: float = Field(ge=0)
    # Ghoster: turn at which the bot stops replying for good. None for other archetypes.
    ghosting_trigger_turn: Optional[int] = Field(default=None, ge=1)
    # Catfish: turn at which the bot asks for money (and keeps asking). None otherwise.
    money_request_trigger_turn: Optional[int] = Field(default=None, ge=1)
    # Character spec for the agent (all optional; archetype defaults apply when empty).
    # ``directive`` is a natural-language steer, e.g. "Build trust, then bring up an emergency."
    directive: Optional[str] = Field(default=None, max_length=600)
    do: List[str] = Field(default_factory=list)
    dont: List[str] = Field(default_factory=list)
    # What each profile photo shows, in photo order, so the agent can talk about its own pictures.
    photo_captions: List[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        default_factory=list, max_length=8
    )


class Persona(BaseModel):
    # Stable identifier used by the seeder to upsert without duplicates.
    persona_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    display_name: str = Field(min_length=1)
    age: int
    gender: str = Field(min_length=1)
    looking_for: str = Field(min_length=1)
    bio: str = Field(min_length=1)
    interests: List[str] = Field(default_factory=list)
    avatar: Optional[str] = None
    personality: str = Field(min_length=1)
    speaking_style: str = Field(min_length=1)
    archetype: Archetype
    likes_back: bool
    agentic_directive: AgenticDirective
    script_bank: ScriptBank

    @field_validator("age")
    @classmethod
    def _adult(cls, age: int) -> int:
        if age < MIN_AGE:
            raise ValueError(f"age must be {MIN_AGE} or older")
        return age

    @model_validator(mode="after")
    def _check_archetype(self) -> "Persona":
        missing = [k for k in REQUIRED_SCRIPT_KEYS[self.archetype] if not getattr(self.script_bank, k)]
        if missing:
            raise ValueError(f"script_bank missing lines for: {', '.join(missing)}")
        d = self.agentic_directive
        if self.archetype is Archetype.GHOSTER and d.ghosting_trigger_turn is None:
            raise ValueError("Ghoster requires ghosting_trigger_turn")
        if self.archetype is Archetype.CATFISH and d.money_request_trigger_turn is None:
            raise ValueError("Catfish requires money_request_trigger_turn")
        return self


class PersonaBank(BaseModel):
    personas: List[Persona]

    @model_validator(mode="after")
    def _unique_ids(self) -> "PersonaBank":
        ids = [p.persona_id for p in self.personas]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate persona_id")
        return self
