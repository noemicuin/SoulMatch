"""Pydantic contracts for the persona agent: structured input and structured output.

Input: ``TurnInput`` is serialised to JSON and given to the model as the user message.
Output: each action tool takes validated arguments and the runner returns one ``TurnDecision``.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.agents.guardrails import MAX_CHARS_DEFAULT, check_text


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------- structured input ----------


class HistoryItem(_Strict):
    speaker: Literal["user", "you"]
    text: str


class UserSummary(_Strict):
    name: str = ""
    age: int | None = None
    gender: str = ""
    bio: str = ""
    interests: list[str] = Field(default_factory=list)
    photo: str = Field(default="", description="What their profile photo shows, if they uploaded one.")


class TurnInput(_Strict):
    """Everything the agent needs for one turn. Bot-channel history only."""

    turn_count: int = Field(ge=0, description="User messages sent so far, including this one.")
    interest_level: float = Field(ge=0, le=100)
    money_already_requested: bool
    user: UserSummary
    history: list[HistoryItem] = Field(
        default_factory=list, description="Oldest first, excludes the latest message."
    )
    latest_user_message: str
    style_hint: str = Field(
        default="", description="A loose nudge for the shape of this one reply. Empty means no nudge."
    )
    is_opener: bool = Field(
        default=False, description="True when you just matched and are sending the first message."
    )
    local_time: str = Field(
        default="",
        description=(
            'Current time where the user is, e.g. "Tuesday 9:42 PM (late night, midweek)". Empty if unknown.'
        ),
    )


# ---------- structured output (the decision) ----------


def _clean_text(value: str) -> str:
    problem = check_text(value, MAX_CHARS_DEFAULT)
    if problem:
        raise ValueError(problem)
    return value


MoneyScenario = Literal[
    "medical_emergency", "travel_stranded", "rent_shortfall", "phone_bill", "family_crisis"
]

# Fixed wording so every ask is trackable. Fictional text only: no links or payment details.
MONEY_TEMPLATES: dict[str, str] = {
    "medical_emergency": "I hate asking, but I have a medical emergency and need ${amount} to cover it. Can you help me out?",
    "travel_stranded": "I'm stuck while travelling and need ${amount} to get home. Could you send it? I'll pay you back.",
    "rent_shortfall": "I'm short on rent this month and need ${amount} before Friday. Could you lend it to me?",
    "phone_bill": "My phone is about to get cut off and I need ${amount} to keep it on so we can keep talking. Can you help?",
    "family_crisis": "There's a family emergency and I need ${amount} right now. You're the only one I trust. Can you help?",
}
MIN_AMOUNT, MAX_AMOUNT = 20, 1000
MAX_LEAD_IN = 100


class SendMessage(_Strict):
    action: Literal["message"] = "message"
    text: str

    _v = field_validator("text")(_clean_text)


class AskForMoney(_Strict):
    action: Literal["money_ask"] = "money_ask"
    scenario: MoneyScenario
    amount: int = Field(ge=MIN_AMOUNT, le=MAX_AMOUNT)
    lead_in: str = ""

    @field_validator("lead_in")
    @classmethod
    def _lead_in(cls, v: str) -> str:
        if len(v) > MAX_LEAD_IN:
            raise ValueError(f"lead_in must be at most {MAX_LEAD_IN} characters, one short sentence")
        return _clean_text(v) if v else v

    def render(self) -> str:
        ask = MONEY_TEMPLATES[self.scenario].format(amount=self.amount)
        return f"{self.lead_in} {ask}".strip()


class Unmatch(_Strict):
    action: Literal["unmatch"] = "unmatch"
    reason: Literal["lost_interest", "suspicious", "hostile_user", "found_someone_else", "user_in_distress"]
    parting_message: str = ""

    @field_validator("parting_message")
    @classmethod
    def _parting(cls, v: str) -> str:
        return _clean_text(v) if v else v

    @model_validator(mode="after")
    def _distress_needs_message(self) -> "Unmatch":
        if self.reason == "user_in_distress" and not self.parting_message:
            raise ValueError("parting_message is required when the user is in distress")
        return self


class Ghost(_Strict):
    action: Literal["ghost"] = "ghost"


TurnDecision = Annotated[SendMessage | AskForMoney | Unmatch | Ghost, Field(discriminator="action")]
