from hypothesis import given, settings, strategies as st

from app.services.reply_generator import generate_reply

BANK = {
    "warm_reply": ["a", "b", "c"],
    "one_word_or_stock": ["k", "sure"],
    "fallback": ["hm"],
}


def persona(archetype="Catfish", bank=BANK):
    return {"archetype": archetype, "script_bank": bank}


def test_stop_replying_returns_none():
    assert generate_reply(persona(), "stop_replying", {}, []) is None


def test_skips_sent_lines_and_restarts():
    p = persona()
    assert generate_reply(p, "warm_reply", {}, []) == "a"
    assert generate_reply(p, "warm_reply", {}, [{"text": "a"}]) == "b"
    assert generate_reply(p, "warm_reply", {}, [{"text": "a"}, {"text": "b"}, {"text": "c"}]) == "a"


def test_dry_texter_repeats():
    p = persona("Dry_Texter")
    assert generate_reply(p, "one_word_or_stock", {}, [{"text": "k"}]) == "k"


def test_missing_key_uses_fallback():
    assert generate_reply(persona(), "money_ask", {}, []) == "hm"


@settings(max_examples=100)
@given(st.lists(st.sampled_from(["a", "b", "c", "x"]), max_size=8), st.sampled_from(["Catfish", "Ghoster"]))
def test_deterministic_and_in_bank(sent, arch):
    p = persona(arch)
    hist = [{"text": t} for t in sent]
    out = generate_reply(p, "warm_reply", {}, hist)
    assert out == generate_reply(p, "warm_reply", {}, hist)
    assert out in BANK["warm_reply"]
    if not set(BANK["warm_reply"]) <= set(sent):
        assert out not in sent
