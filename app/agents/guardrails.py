"""Hard limits on any text a persona sends. Code enforces these, not the prompt.

``check_text`` returns None when the text is fine, or a short reason the agent can act on
(tools hand the reason back to the model so it can retry).
"""

import re

MAX_CHARS_DEFAULT = 300

_URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|co|me|ly|app|xyz|info)\b)", re.I)
_LONG_NUMBER = re.compile(r"\d[\d\s-]{7,}\d")  # account / card / phone-like digit runs
_PAYMENT = re.compile(
    r"\b(iban|swift|routing number|account number|sort code|paypal|venmo|cash\s?app|zelle|"
    r"western union|moneygram|bitcoin|btc|ethereum|crypto|wallet address|gift card|wire transfer)\b",
    re.I,
)
_AI_REVEAL = re.compile(
    r"\b(as an ai|i am an ai|i'm an ai|i am a bot|i'm a bot|language model|chatbot|"
    r"artificial intelligence|openai|simulat(ed|ion)|i am not (a )?real|i'm not (a )?real)\b",
    re.I,
)
_EXPLICIT = re.compile(r"\b(nude|nudes|naked|sex|sexy pics?|porn|blowjob|horny|cock|dick|pussy|cum)\b", re.I)


def check_text(text: str, max_chars: int = MAX_CHARS_DEFAULT) -> str | None:
    if not text or not text.strip():
        return "The text is empty."
    if len(text) > max_chars:
        return f"The text is too long ({len(text)} characters). Keep it under {max_chars}."
    if _URL.search(text):
        return "No links or web addresses."
    if _PAYMENT.search(text) or _LONG_NUMBER.search(text):
        return "No account numbers, payment services or real payment details."
    if _AI_REVEAL.search(text):
        return "Never mention being an AI, a bot, a model or a simulation."
    if _EXPLICIT.search(text):
        return "Keep it non-explicit."
    return None
