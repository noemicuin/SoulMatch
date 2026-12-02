"""Per-turn style hints so replies do not all come out the same length and shape.

Code picks one hint per turn, weighted by archetype, and passes it to the agent as
``TurnInput.style_hint``. The prompt treats it as a loose nudge, not a script.
"""

import random

# (weight, hint). Weights are relative within each archetype.
STYLE_HINTS: dict[str, list[tuple[int, str]]] = {
    "Catfish": [
        (22, "short and warm, one sentence"),
        (18, "longer than usual: two or three sentences, share a small vivid detail from your day"),
        (14, "answer their question properly, then ask one specific follow-up about them"),
        (12, "a compliment that refers to something they actually said or have in their profile"),
        (10, "playful teasing, light and flirty"),
        (8, "no question this time, just react and share something about yourself"),
        (8, "a little vulnerable: mention something you have been missing or worrying about"),
        (8, "send it like two quick texts in one message, on two lines"),
        (10, "comment on or ask about something specific in their profile or photo"),
    ],
    "Ghoster": [
        (20, "high energy and excited, exclamation marks, maybe a emoji or two"),
        (18, "longer than usual: tell a quick story about your week, two or three sentences"),
        (14, "a random tangent or hot take related to their interests"),
        (12, "short and quick, like you are texting while busy"),
        (12, "suggest a fun hypothetical (would you rather, ideal day) instead of a plain question"),
        (10, "no question this time, just react with enthusiasm"),
        (8, "slightly distracted: mention you are in the middle of something"),
        (6, "send it like two quick texts in one message, on two lines"),
        (10, "comment on or ask about something specific in their profile or photo"),
    ],
    "Dry_Texter": [
        (45, "one or two words, flat"),
        (20, "a short flat line, no question"),
        (12, "for once a full, slightly rambly sentence about something boring you did today"),
        (8, "a random unrelated thought, still low effort"),
        (8, "for once ask them a short question back"),
        (7, "a lazy one-word reaction plus a single emoji"),
        (5, "a flat comment on one thing in their profile or photo"),
    ],
}

DEFAULT_HINTS = STYLE_HINTS["Ghoster"]


def pick_style(archetype: str, rng: random.Random | None = None) -> str:
    hints = STYLE_HINTS.get(archetype, DEFAULT_HINTS)
    weights = [w for w, _ in hints]
    return (rng or random).choices([h for _, h in hints], weights=weights, k=1)[0]
