"""One-line description of a user's uploaded profile photo, so personas can comment on it.

Called once per upload, only in agent mode. The description is neutral: setting, activity,
objects and pets, never the person's body, looks, ethnicity or age. Any failure returns None
and the persona simply does not know what is in the photo.
"""

import base64
import logging
from pathlib import Path

from app.agents.guardrails import check_text
from app.config import get_settings

logger = logging.getLogger(__name__)
MAX_CHARS = 200
PROMPT = (
    "Describe this dating-profile photo in one short neutral sentence: the setting, what the person "
    "is doing, and notable objects or pets. Do not describe their body, attractiveness, ethnicity or "
    "age, and do not guess who they are."
)


def _call(image_b64: str) -> str:
    from openai import OpenAI

    settings = get_settings()
    client = OpenAI(api_key=settings.openai_api_key, timeout=20)
    r = client.responses.create(
        model=settings.persona_model,
        max_output_tokens=80,
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": PROMPT},
                    {
                        "type": "input_image",
                        "image_url": f"data:image/jpeg;base64,{image_b64}",
                        "detail": "low",
                    },
                ],
            }
        ],
    )
    return r.output_text or ""


def describe_photo(path: Path) -> str | None:
    settings = get_settings()
    if settings.reply_mode != "agent" or not settings.openai_api_key:
        return None
    try:
        text = " ".join(_call(base64.b64encode(path.read_bytes()).decode()).split())
    except Exception as exc:  # noqa: BLE001 - a missing caption must never block an upload
        logger.warning("photo description failed (%s: %s)", type(exc).__name__, exc)
        return None
    text = text[:MAX_CHARS].rstrip()
    if not text or check_text(text, MAX_CHARS) is not None:
        return None
    return text
