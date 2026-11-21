import pytest

from app.llm import client as client_mod
from app.llm.client import LLMError, RealLLMClient, build_llm_client, truncate_response
from app.llm.prompts import build_messages, build_system_prompt, compile_prompt
from tests.conftest import FakeLLMClient

PERSONA = {
    "display_name": "Mia", "age": 27, "gender": "female", "bio": "Loves hiking",
    "interests": ["hiking", "coffee"], "personality": "warm and playful",
    "speaking_style": "lowercase, emojis",
    "agentic_directive": {"money_request_trigger_turn": 7, "reply_delay_seconds": 3},
}


def msg(i, channel, sender, text):
    return {"id": i, "channel": channel, "sender_id": sender, "text": text}


def test_system_prompt_contents_and_no_thresholds():
    p = build_system_prompt(PERSONA, "warm and curious", {"display_name": "Sam", "bio": "chef"})
    for s in ("Mia", "warm and playful", "lowercase, emojis", "warm and curious", "Sam", "chef", "AI"):
        assert s in p
    assert "money_request_trigger_turn" not in p and "7" not in p.split("Style:")[0].replace("27", "")


def test_history_bot_channel_only_and_limit():
    hist = [msg(i, "bot", 1 if i % 2 else 2, f"b{i}") for i in range(15)]
    hist.insert(3, msg(99, "partner", 2, "SECRET PARTNER TEXT"))
    hist.insert(5, msg(98, "event", None, "ghosted"))
    out = build_messages(hist, bot_id=1)
    assert len(out) <= 10
    assert all("SECRET" not in m["content"] and m["content"] != "ghosted" for m in out)
    assert out[0]["role"] == "user"
    _, msgs = compile_prompt(PERSONA, "t", None, hist, 1)
    assert "SECRET PARTNER TEXT" not in str(msgs)


def test_user_message_not_duplicated():
    hist = [msg(1, "bot", 2, "hi")]
    assert len(build_messages(hist, 1, "hi")) == 1
    assert build_messages(hist, 1, "yo")[-1]["content"] == "yo"


def test_fake_client_usable_with_compiled_prompt():
    fake = FakeLLMClient("hey")
    sp, ms = compile_prompt(PERSONA, "warm", None, [msg(1, "bot", 2, "hi")], 1)
    assert fake.complete(sp, ms) == "hey"


def test_truncate():
    assert truncate_response("a" * 50, 10) == "a" * 10
    assert truncate_response("  hi  ", 10) == "hi"


def _client(**kw):
    return RealLLMClient("openai", "k", "m", max_response_chars=20, **kw)


def test_retry_once_then_success(monkeypatch):
    c = _client()
    calls = []

    def call(sp, ms):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("slow")
        return "x" * 100

    monkeypatch.setattr(c, "_call", call)
    assert c.complete("s", []) == "x" * 20
    assert len(calls) == 2


def test_failure_signal_after_retry(monkeypatch):
    c = _client()
    calls = []
    monkeypatch.setattr(c, "_call", lambda sp, ms: calls.append(1) or (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(LLMError):
        c.complete("s", [])
    assert len(calls) == 2


def test_empty_response_is_failure(monkeypatch):
    c = _client()
    monkeypatch.setattr(c, "_call", lambda sp, ms: "  ")
    with pytest.raises(LLMError):
        c.complete("s", [])


class S:
    def __init__(self, mode, key):
        self.reply_mode, self.llm_api_key = mode, key
        self.llm_provider, self.llm_model = "openai", "m"
        self.llm_timeout_seconds, self.llm_max_response_chars = 5, 100


def test_not_constructed_in_scripted_or_without_key(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("constructed")

    monkeypatch.setattr(client_mod, "RealLLMClient", boom)
    assert build_llm_client(S("scripted", "key")) is None
    assert build_llm_client(S("llm", None)) is None


def test_built_in_llm_mode_without_sdk_call():
    c = build_llm_client(S("llm", "key"))
    assert isinstance(c, RealLLMClient) and c._sdk is None
