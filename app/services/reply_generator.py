"""Reply Generator (owned by Dev B): turns a chosen action into message text.

Scripted mode picks a line from the persona's own Script_Bank with no LLM call.
Llm mode uses the LLM client and falls back to scripted lines on failure.
"""
import logging
from typing import Any

logger = logging.getLogger(__name__)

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


_ACTION_TONES = {
    "warm_reply": "warm and friendly",
    "enthusiastic_reply": "enthusiastic and flirty, but respectful",
    "one_word_or_stock": "short, flat and disinterested",
    "money_ask": "casually asking the user for money, in a believable way",
    "opener": "friendly opening message to start the chat",
}

_client_cache: dict = {}


def effective_reply_mode(settings: Any = None) -> str:
    """Return ``llm`` only when llm mode is configured and an API key exists, else ``scripted``."""
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    mode = getattr(settings, "reply_mode", "scripted")
    if mode == "llm":
        key = getattr(settings, "llm_api_key", None)
        if not key or not str(key).strip():
            logger.warning("Reply mode is 'llm' but no API key is set; using scripted mode")
            return "scripted"
        return "llm"
    return "scripted"


def _get_client(settings: Any) -> Any:
    from app.llm.client import build_llm_client

    key = (settings.reply_mode, settings.llm_provider, settings.llm_api_key, settings.llm_model)
    if key not in _client_cache:
        _client_cache[key] = build_llm_client(settings)
    return _client_cache[key]


def _generate_llm_reply(
    persona: Any,
    action: str,
    conversation_state: Any,
    history: list | None,
    *,
    client: Any,
    tone: str | None = None,
    user_profile: Any = None,
    bot_id: Any = None,
    user_message: str | None = None,
) -> str | None:
    """Ask the LLM for text. Returns None if the response is empty; exceptions propagate."""
    from app.llm.prompts import compile_prompt

    if bot_id is None:
        bot_id = _get(persona, "id")
    tone = tone or _ACTION_TONES.get(action, "natural")
    system_prompt, messages = compile_prompt(persona, tone, user_profile, history or [], bot_id, user_message)
    if not messages:
        messages = [{"role": "user", "content": "(the match just started the chat; send your first message)"}]
    text = client.complete(system_prompt, messages)
    text = (text or "").strip()
    return text or None


def generate_reply(
    persona: Any,
    action: str,
    conversation_state: Any,
    history: list,
    *,
    tone: str | None = None,
    user_profile: Any = None,
    llm_client: Any = None,
    bot_id: Any = None,
    user_message: str | None = None,
    settings: Any = None,
) -> str | None:
    """Return the reply text for ``action``, or None for stop replying.

    In llm mode the text comes from the LLM client; any failure, timeout or empty
    response falls back to a scripted line. In scripted mode no client is built or called.
    ``llm_client`` may be injected (used only when the effective mode is llm).
    """
    if action == STOP_ACTION:
        return None
    if settings is None:
        from app.config import get_settings

        settings = get_settings()
    if effective_reply_mode(settings) == "llm":
        try:
            client = llm_client if llm_client is not None else _get_client(settings)
            if client is not None:
                text = _generate_llm_reply(
                    persona, action, conversation_state, history,
                    client=client, tone=tone, user_profile=user_profile,
                    bot_id=bot_id, user_message=user_message,
                )
                if text:
                    return text
        except Exception as exc:  # noqa: BLE001 - any LLM failure falls back to scripted
            logger.warning("LLM reply failed (%s: %s); using scripted line", type(exc).__name__, exc)
    return select_scripted_line(persona, action, conversation_state, history)
