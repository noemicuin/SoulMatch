from datetime import datetime, timezone

from app.models import Match, User
from app.serializers import serialize_bot, serialize_match

HIDDEN = {"archetype", "personality", "speaking_style", "agentic_directive",
          "script_bank", "likes_back", "persona_id"}
STATE = {"mood", "interest_level", "turn_count", "ghosted", "money_requested",
         "last_user_message_at"}


def _bot() -> User:
    return User(id=5, kind="bot", display_name="Mia", age=27, gender="female",
                looking_for="male", bio="hi", interests=["art"], avatar="a.png",
                persona_id="p1", personality="x", speaking_style="y",
                archetype="Catfish", likes_back=True,
                agentic_directive={"a": 1}, script_bank={"k": ["v"]})


def test_bot_serializer_exposes_only_public_fields():
    out = serialize_bot(_bot())
    assert set(out) == {"id", "display_name", "age", "bio", "avatar", "interests", "photos"}
    assert not HIDDEN & set(out)


def test_match_serializer_hides_conversation_state():
    m = Match(id=1, session_id=1, user_id=2, bot_id=5, status="matched",
              matched_at=datetime.now(timezone.utc), mood="cold",
              interest_level=0.2, turn_count=3, ghosted=True,
              money_requested=False)
    out = serialize_match(m, _bot())
    assert not STATE & set(out)
    assert not HIDDEN & set(out["bot"])
    assert out["bot"]["display_name"] == "Mia"
