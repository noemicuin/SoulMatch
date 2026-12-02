"""bot_chat with the persona agent. ``agent_runner.run_turn`` is replaced: no network."""

import uuid

import pytest
from sqlmodel import select

from app.agents import runner as agent_runner
from app.agents.schemas import AskForMoney, Ghost, SendMessage, Unmatch
from app.config import get_settings
from app.models import AgentRun, Match, Message
from app.services import bot_chat
from tests.test_bot_chat import make


@pytest.fixture(autouse=True)
def agent_mode(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("REPLY_MODE", "agent")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def fake_run(monkeypatch, decision):
    seen = {}

    def run_turn(*, bot, match, user, turn_input, money_requested, ghosted=False, settings=None):
        seen["input"] = turn_input
        row = AgentRun(
            run_id=uuid.uuid4().hex,
            match_id=match.id,
            bot_id=bot.id,
            action=decision.action if decision else "none",
            fallback_used=decision is None,
        )
        return agent_runner.TurnResult(decision=decision, run_id=row.run_id, row=row)

    monkeypatch.setattr(agent_runner, "run_turn", run_turn)
    return seen


def kinds(actions):
    return [a.kind for a in actions]


def test_agent_message_is_stored_and_logged(db_session, monkeypatch):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 100})
    bot_chat.on_match(m, db_session)
    seen = fake_run(monkeypatch, SendMessage(text="lol nice"))
    acts = bot_chat.handle_user_message(m, "hello there?", db_session)
    assert kinds(acts) == ["typing", "message"] and acts[1].text == "lol nice"
    assert acts[1].delay_seconds == pytest.approx(10.0, abs=0.5)  # minus the time the run took
    assert [h.speaker for h in seen["input"].history] == ["you"]  # opener only, not the new message
    assert seen["input"].latest_user_message == "hello there?"
    assert db_session.exec(select(AgentRun).order_by(AgentRun.id.desc())).first().match_id == m.id


def test_agent_money_ask_sets_flag_and_moment(db_session, monkeypatch):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    fake_run(monkeypatch, AskForMoney(scenario="rent_shortfall", amount=200, lead_in="babe"))
    acts = bot_chat.handle_user_message(m, "hi", db_session)
    assert kinds(acts) == ["typing", "message", "moment"]
    assert "$200" in acts[1].text and m.money_requested


def test_agent_ghost_keeps_match_and_stops_agent(db_session, monkeypatch):
    m = make(db_session, "Ghoster", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    fake_run(monkeypatch, Ghost())
    acts = bot_chat.handle_user_message(m, "hi", db_session)
    assert kinds(acts) == ["delivered", "read", "moment"]
    assert m.ghosted and m.status == "matched"

    def boom(**_):
        raise AssertionError("agent must not run after ghosting")

    monkeypatch.setattr(agent_runner, "run_turn", boom)
    assert kinds(bot_chat.handle_user_message(m, "??", db_session)) == ["delivered", "read"]


def test_agent_unmatch_closes_match(db_session, monkeypatch):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    fake_run(monkeypatch, Unmatch(reason="lost_interest", parting_message="take care"))
    acts = bot_chat.handle_user_message(m, "hi", db_session)
    assert kinds(acts) == ["typing", "message", "moment"]
    assert db_session.get(Match, m.id).status == "unmatched"
    moments = [x for x in db_session.exec(select(Message)).all() if x.channel == "event"]
    assert [x.moment_type for x in moments] == ["unmatched"]


def test_agent_failure_falls_back_to_scripted(db_session, monkeypatch):
    m = make(db_session, "Dry_Texter", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    fake_run(monkeypatch, None)
    acts = bot_chat.handle_user_message(m, "hi", db_session)
    assert acts[1].text == "k"  # scripted one_word_or_stock line
    assert db_session.exec(select(AgentRun).order_by(AgentRun.id.desc())).first().fallback_used


def test_reply_wait_is_randomised_and_capped(monkeypatch):
    monkeypatch.setenv("REPLY_JITTER", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(bot_chat.random, "random", lambda: 0.5)  # not distracted
    monkeypatch.setattr(bot_chat.random, "uniform", lambda a, b: 1.5)
    # 30s / speed 6 = 5s, x1.5 = 7.5s, plus 50 chars of typing at 0.04 = 2s
    assert bot_chat._reply_wait(30, 6, "x" * 50) == pytest.approx(9.5)
    monkeypatch.setattr(bot_chat.random, "random", lambda: 0.0)  # distracted
    assert bot_chat._reply_wait(90, 6, "x" * 50) == bot_chat.MAX_WAIT_SECONDS


def test_reply_wait_is_exact_without_jitter():
    assert bot_chat._reply_wait(30, 6, "x" * 50) == pytest.approx(5.0)


def test_opener_is_written_by_the_agent_from_the_users_profile(db_session, monkeypatch):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0})
    seen = fake_run(monkeypatch, SendMessage(text="ok a fellow hiker, favourite trail?"))
    acts = bot_chat.on_match(m, db_session)
    assert [a.text for a in acts] == ["ok a fellow hiker, favourite trail?"]
    assert seen["input"].is_opener is True and seen["input"].history == []


def test_opener_falls_back_to_a_scripted_line(db_session, monkeypatch):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0})
    fake_run(monkeypatch, None)
    assert [a.text for a in bot_chat.on_match(m, db_session)] == ["hey you"]  # script_bank opener


def test_opener_only_allows_send_message():
    from types import SimpleNamespace as NS

    from app.agents import tools

    captured = {}
    real = tools.TurnContext

    def spy(**kw):
        captured.update(kw)
        return real(**kw)

    bot = NS(
        id=1,
        persona_id="p",
        display_name="B",
        age=30,
        gender="male",
        bio="",
        interests=[],
        personality="",
        speaking_style="",
        archetype="Catfish",
        agentic_directive={},
    )
    ti = agent_runner.build_turn_input(
        user=NS(display_name="U"),
        history=[],
        turn_count=0,
        interest=50,
        money_requested=False,
        message="",
        is_opener=True,
    )
    import app.agents.runner as r

    orig = r.TurnContext
    r.TurnContext = spy
    try:
        agent_runner.run_turn(
            bot=bot, match=NS(id=1, session_id=1), user=NS(), turn_input=ti, money_requested=False
        )
    finally:
        r.TurnContext = orig
    assert captured["allowed_tools"] == ("send_message",)
