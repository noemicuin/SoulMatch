"""Reply Generator (owned by Dev B): turns a chosen action into scripted message text.
Picks a line from the persona's own Script_Bank with no LLM call. Used in scripted mode
and as the fallback when the persona agent fails, times out, or there is no API key.
"""
from typing import Any

STOP_ACTION = "stop_replying"
ACTION_TO_KEY = {
    "warm_reply": "warm_reply",
    "enthusiastic_reply": "enthusiastic_reply",
    "one_word_or_stock": "one_word_or_stock",
    "money_ask": "money_ask",
    "opener": "opener",
}
FALLBACK_KEY = "fallback"


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _archetype(persona: Any) -> str:
    raw = _get(persona, "archetype")
    return str(getattr(raw, "value", raw) or "")


def _history_texts(history: list | None) -> list[str]:
    texts: list[str] = []
    for item in history or []:
        text = item if isinstance(item, str) else _get(item, "text")
        if isinstance(text, str):
            texts.append(text)
    return texts


def _lines(script_bank: Any, key: str) -> list[str]:
    lines = (script_bank or {}).get(key) or []
    return [line for line in lines if isinstance(line, str) and line.strip()]


def select_scripted_line(persona: Any, action: str, conversation_state: Any, history: list | None) -> str | None:
    """Deterministic scripted line selection (requirements 15.1-15.6, 15.9, 8.7)."""
    if action == STOP_ACTION:
        return None

    bank = _get(persona, "script_bank") or {}
    key = ACTION_TO_KEY.get(action, action)
    lines = _lines(bank, key)
    if not lines:
        key = FALLBACK_KEY
        lines = _lines(bank, key)
        if not lines:
            return None

    if _archetype(persona) == "Dry_Texter":
        return lines[0]  # deliberate repetition, no repeat avoidance

    sent = _history_texts(history)
    sent_set = set(sent)
    for line in lines:
        if line not in sent_set:
            return line
    # Every line used: restart from the first line, then cycle.
    used = sum(1 for t in sent if t in set(lines))
    return lines[used % len(lines)]


def generate_reply(
    persona: Any,
    action: str,
    conversation_state: Any,
    history: list,
    **_: Any,
) -> str | None:
    """Return the scripted line for ``action``, or None for stop replying.

    This is the fallback path: the persona agent (``app.agents``) writes its own text.
    """
    return select_scripted_line(persona, action, conversation_state, history)
