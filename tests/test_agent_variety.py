"""Per-turn style hints: weighted by archetype and passed to the agent."""

import random
from collections import Counter

from app.agents.schemas import SendMessage
from app.agents.variety import STYLE_HINTS, pick_style
from app.services import bot_chat
from tests.test_agent_bot_chat import agent_mode, fake_run  # noqa: F401  (agent_mode is a fixture)
from tests.test_bot_chat import make


def test_every_archetype_mixes_short_and_long_hints():
    for archetype, hints in STYLE_HINTS.items():
        texts = " ".join(h for _, h in hints)
        assert "longer" in texts or "rambly" in texts, archetype
        assert all(w > 0 for w, _ in hints)


def test_dry_texter_is_mostly_flat_but_sometimes_longer():
    rng = random.Random(7)
    counts = Counter(pick_style("Dry_Texter", rng) for _ in range(2000))
    flat = counts["one or two words, flat"] + counts["a short flat line, no question"]
    longer = sum(n for h, n in counts.items() if "rambly" in h)
    assert flat > 1100 and 100 < longer < 400


def test_unknown_archetype_still_gets_a_hint():
    assert pick_style("Mystery", random.Random(1))


def test_style_hint_reaches_the_agent(db_session, monkeypatch):
    m = make(db_session, "Ghoster", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    seen = fake_run(monkeypatch, SendMessage(text="haha"))
    bot_chat.handle_user_message(m, "hi", db_session)
    assert seen["input"].style_hint in {h for _, h in STYLE_HINTS["Ghoster"]}
