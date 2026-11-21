"""Behavior Director (owned by Dev B): deterministic action, delay and ghosting decisions."""
from dataclasses import dataclass

ACTIONS = ("warm_reply", "enthusiastic_reply", "one_word_or_stock", "money_ask", "stop_replying")


@dataclass
class Decision:
    action: str
    delay_seconds: float = 0.0
    reply: bool = True


def decide(directive: dict, conversation_state: dict, user_message: str) -> Decision:
    raise NotImplementedError
