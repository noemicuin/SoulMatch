import pytest
from pydantic import ValidationError

from app.agents.characters import ALLOWED_TOOLS
from app.agents.guardrails import check_text
from app.agents.schemas import AskForMoney, SendMessage, TurnInput, Unmatch, UserSummary
from app.agents.tools import TurnContext, _commit


@pytest.mark.parametrize(
    "text",
    [
        "check out www.example.com",
        "send it to https://pay.me/x",
        "my iban is DE89 3704 0044 0532 0130 00",
        "venmo me",
        "as an AI I can't",
        "I'm a bot",
        "",
        "x" * 400,
    ],
)
def test_guardrail_blocks(text):
    assert check_text(text) is not None


def test_guardrail_allows_normal_text():
    assert check_text("haha that's so sweet, tell me more about your trip 😊") is None


def test_send_message_validates_text():
    with pytest.raises(ValidationError):
        SendMessage(text="visit www.scam.com")


def test_money_ask_renders_fixed_wording_and_bounds_amount():
    ask = AskForMoney(scenario="phone_bill", amount=80, lead_in="hey you")
    assert ask.render().startswith("hey you ")
    assert "$80" in ask.render()
    with pytest.raises(ValidationError):
        AskForMoney(scenario="phone_bill", amount=5000)
    with pytest.raises(ValidationError):
        AskForMoney(scenario="bitcoin_scheme", amount=100)  # type: ignore[arg-type]


def test_unmatch_reason_must_be_known():
    with pytest.raises(ValidationError):
        Unmatch(reason="bored")  # type: ignore[arg-type]


def test_turn_input_is_strict():
    with pytest.raises(ValidationError):
        TurnInput(
            turn_count=1,
            interest_level=500,
            money_already_requested=False,
            user=UserSummary(),
            latest_user_message="hi",
        )


def test_archetype_tool_permissions():
    assert "ask_for_money" in ALLOWED_TOOLS["Catfish"]
    assert "ask_for_money" not in ALLOWED_TOOLS["Dry_Texter"]
    assert "ghost" in ALLOWED_TOOLS["Ghoster"] and "ghost" not in ALLOWED_TOOLS["Catfish"]
    assert all("unmatch" in t for t in ALLOWED_TOOLS.values())


def test_commit_enforces_permissions_and_single_action():
    ctx = TurnContext(allowed_tools=("send_message",))
    assert "not allowed" in (_commit(ctx, "ghost", SendMessage(text="hi")) or "")
    assert _commit(ctx, "send_message", SendMessage(text="hi")) == "done"
    assert "already acted" in (_commit(ctx, "send_message", SendMessage(text="again")) or "")


def test_commit_blocks_after_ghost():
    ctx = TurnContext(allowed_tools=("send_message",), ghosted=True)
    assert "ghosted" in (_commit(ctx, "send_message", SendMessage(text="hi")) or "")


def test_unmatch_accepts_distress_reason():
    assert (
        Unmatch(reason="user_in_distress", parting_message="please reach out to someone you trust").reason
        == "user_in_distress"
    )


def test_distress_unmatch_requires_parting_message():
    with pytest.raises(ValidationError):
        Unmatch(reason="user_in_distress")


def test_blank_env_values_count_as_unset(monkeypatch):
    from app import config

    monkeypatch.setenv("REPLY_MODE", "")
    monkeypatch.setenv("PHOENIX_COLLECTOR_ENDPOINT", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    config.get_settings.cache_clear()
    s = config.get_settings()
    assert s.reply_mode == "scripted" and s.phoenix_collector_endpoint is None
