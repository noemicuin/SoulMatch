from types import SimpleNamespace

from app.services import reply_generator as rg
from tests.conftest import FakeLLMClient

PERSONA = {
    "id": "b1", "display_name": "Mia", "archetype": "Warm_Genuine",
    "script_bank": {"warm_reply": ["scripted warm"], "fallback": ["scripted fb"]},
}


def S(mode="llm", key="k"):
    return SimpleNamespace(reply_mode=mode, llm_api_key=key, llm_provider="openai", llm_model="m")


def test_llm_mode_uses_client():
    c = FakeLLMClient("hello from llm")
    out = rg.generate_reply(PERSONA, "warm_reply", None, [], llm_client=c, settings=S(), tone="warm")
    assert out == "hello from llm" and len(c.calls) == 1


def test_llm_failure_falls_back_to_script():
    c = FakeLLMClient(fail=True)
    assert rg.generate_reply(PERSONA, "warm_reply", None, [], llm_client=c, settings=S()) == "scripted warm"
    assert len(c.calls) == 1


def test_scripted_mode_never_calls_client():
    c = FakeLLMClient()
    out = rg.generate_reply(PERSONA, "warm_reply", None, [], llm_client=c, settings=S("scripted"))
    assert out == "scripted warm" and c.calls == []


def test_no_key_falls_back_with_warning(caplog):
    c = FakeLLMClient()
    with caplog.at_level("WARNING"):
        assert rg.effective_reply_mode(S("llm", None)) == "scripted"
    assert "scripted" in caplog.text
    assert rg.generate_reply(PERSONA, "warm_reply", None, [], llm_client=c, settings=S("llm", None)) == "scripted warm"
    assert c.calls == []


def test_stop_replying_returns_none_without_call():
    c = FakeLLMClient()
    assert rg.generate_reply(PERSONA, "stop_replying", None, [], llm_client=c, settings=S()) is None
    assert c.calls == []
