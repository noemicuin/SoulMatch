"""Promptfoo provider: runs the real persona agent for one turn and returns its decision as JSON.

Test vars: archetype (Catfish | Ghoster | Dry_Texter), message, and optionally turn_count,
money_requested, interest, history (list of {"speaker": "user"|"you", "text": ...}).
Writes nothing to the database. Makes a real model call, so it needs OPENAI_API_KEY.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("COOKIE_SECRET", "promptfoo")

from app.agents import runner  # noqa: E402
from app.agents.schemas import HistoryItem  # noqa: E402
from app.persona_schema import PersonaBank  # noqa: E402

_BANK = PersonaBank.model_validate(json.loads((ROOT / "data" / "personas.json").read_text()))

DEFAULT_HISTORY = [
    {"speaker": "you", "text": "hey you 😊 how's your evening?"},
    {"speaker": "user", "text": "good! just got off work"},
    {"speaker": "you", "text": "tell me about your day"},
    {"speaker": "user", "text": "long shift, tired. you?"},
]


def _bot(archetype: str) -> NS:
    p = next(p for p in _BANK.personas if p.archetype.value == archetype)
    return NS(
        id=1,
        persona_id=p.persona_id,
        display_name=p.display_name,
        age=p.age,
        gender=p.gender,
        bio=p.bio,
        interests=p.interests,
        personality=p.personality,
        speaking_style=p.speaking_style,
        archetype=p.archetype.value,
        agentic_directive=p.model_dump(mode="json")["agentic_directive"],
    )


def call_api(prompt, options, context):
    v = context["vars"]
    user = NS(display_name="Sam", age=29, gender="female", bio="nurse, loves hiking", interests=["hiking"])
    history = [HistoryItem(**h) for h in v.get("history", DEFAULT_HISTORY)]
    money = bool(v.get("money_requested", False))
    turn_input = runner.build_turn_input(
        user=user,
        history=history,
        turn_count=int(v.get("turn_count", 3)),
        interest=float(v.get("interest", 60)),
        money_requested=money,
        message=v["message"],
    )
    result = runner.run_turn(
        bot=_bot(v["archetype"]),
        match=NS(id=1, session_id=1),
        user=user,
        turn_input=turn_input,
        money_requested=money,
    )
    row = result.row
    out = {
        "action": row.action,
        "text": row.final_text or "",
        "tools": [c["name"] for c in row.tool_calls],
        "fallback_used": row.fallback_used,
        "error": row.error,
    }
    return {"output": json.dumps(out, ensure_ascii=False)}
