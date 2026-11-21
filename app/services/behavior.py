"""Behavior Director (owned by Dev B): deterministic action, delay and ghosting decisions.

Pure function of (agentic directive, Conversation_State, user message). No LLM, no I/O,
no dependence on REPLY_MODE.

Inputs:
- ``directive``: the bot's agentic_directive dict (``reply_delay_seconds``,
  ``ghosting_trigger_turn``, ``money_request_trigger_turn``). The caller may add an
  ``archetype`` key ("Catfish", "Ghoster", "Dry_Texter"). Without it the archetype is
  inferred from which trigger is set.
- ``conversation_state``: dict with ``turn_count`` (already incremented for the current
  user message), ``ghosted``, ``money_requested``, ``interest_level``.
"""
from dataclasses import dataclass

ACTIONS = ("warm_reply", "enthusiastic_reply", "one_word_or_stock", "money_ask", "stop_replying")

TONES = {
    "warm_reply": "warm, curious and caring; short texting style",
    "enthusiastic_reply": "upbeat and excited; short texting style",
    "one_word_or_stock": "flat and minimal; one word or a stock line, no questions",
    "money_ask": "warm but urgent; ask for money to cover a personal emergency",
    "stop_replying": "",
}

ENTHUSIASTIC_INTEREST = 60


@dataclass
class Decision:
    action: str
    delay_seconds: float = 0.0
    reply: bool = True
    tone: str = ""
    ask_for_money: bool = False


def _archetype(directive: dict) -> str:
    raw = directive.get("archetype")
    raw = getattr(raw, "value", raw)
    if raw:
        return str(raw)
    if directive.get("money_request_trigger_turn") is not None:
        return "Catfish"
    if directive.get("ghosting_trigger_turn") is not None:
        return "Ghoster"
    return "Dry_Texter"


def _make(action: str, delay: float) -> Decision:
    if action == "stop_replying":
        return Decision(action, delay, False, TONES[action], False)
    return Decision(action, delay, True, TONES[action], action == "money_ask")


def decide(directive: dict, conversation_state: dict, user_message: str) -> Decision:
    delay = float(directive.get("reply_delay_seconds") or 0.0)
    turn = int(conversation_state.get("turn_count") or 0)
    interest = conversation_state.get("interest_level") or 0
    archetype = _archetype(directive)

    if conversation_state.get("ghosted"):
        return _make("stop_replying", delay)

    if archetype == "Dry_Texter":
        return _make("one_word_or_stock", delay)

    if archetype == "Ghoster":
        trigger = directive.get("ghosting_trigger_turn")
        if trigger is not None and turn >= trigger:
            return _make("stop_replying", delay)
        return _make("enthusiastic_reply", delay)

    # Catfish
    trigger = directive.get("money_request_trigger_turn")
    if conversation_state.get("money_requested") or (trigger is not None and turn >= trigger):
        return _make("money_ask", delay)
    return _make("enthusiastic_reply" if interest >= ENTHUSIASTIC_INTEREST else "warm_reply", delay)
