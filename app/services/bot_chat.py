"""Bot Chat Engine (owned by Dev B)."""
from dataclasses import dataclass

from app.models import Match


@dataclass
class BotAction:
    """One bot-side outcome: a message, typing indicator, delivery status or Moment."""
    kind: str  # message | typing | delivered | read | moment
    text: str | None = None
    delay_seconds: float = 0.0
    moment_type: str | None = None


def on_match(match: Match) -> list[BotAction]:
    """Initialise Conversation_State on the Match and schedule the persona's opener."""
    raise NotImplementedError


def handle_user_message(match: Match, text: str) -> list[BotAction]:
    """Process a user message: Behavior Director picks the action, Reply Generator
    supplies the text. Returns the actions to deliver."""
    raise NotImplementedError
