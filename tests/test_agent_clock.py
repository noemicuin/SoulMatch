"""Time-aware replies: the user's timezone becomes local_time in the agent's input."""

from datetime import UTC, datetime

import pytest

from app.agents.clock import describe_local_time, part_of_day, part_of_week, valid_timezone
from app.agents.schemas import SendMessage
from app.services import bot_chat
from tests.test_agent_bot_chat import agent_mode, fake_run  # noqa: F401  (agent_mode is a fixture)
from tests.test_bot_chat import make

NOON_UTC = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # a Tuesday


def test_describe_local_time_converts_to_the_zone():
    assert describe_local_time("UTC", NOON_UTC) == "Tuesday 12:00 PM (afternoon, midweek)"
    assert describe_local_time("America/New_York", NOON_UTC) == "Tuesday 7:00 AM (early morning, midweek)"
    assert describe_local_time("Asia/Tokyo", NOON_UTC) == "Tuesday 9:00 PM (late night, midweek)"
    # Sunday night in Los Angeles is already Monday afternoon in Sydney.
    sunday_night = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)
    assert describe_local_time("America/Los_Angeles", sunday_night) == "Sunday 9:00 PM (late night, weekend)"
    assert (
        describe_local_time("Australia/Sydney", sunday_night)
        == "Monday 4:00 PM (afternoon, start of the week)"
    )


def test_part_of_week():
    assert [part_of_week(d) for d in range(7)] == [
        "start of the week",
        "midweek",
        "midweek",
        "midweek",
        "end of the week",
        "weekend",
        "weekend",
    ]


@pytest.mark.parametrize("bad", [None, "", "Not/AZone", "x" * 100, 42, "../etc/passwd"])
def test_unknown_timezones_give_no_time(bad):
    assert valid_timezone(bad) is None
    assert describe_local_time(bad, NOON_UTC) == ""


def test_part_of_day_boundaries():
    assert [part_of_day(h) for h in (4, 5, 8, 12, 17, 21, 0)] == [
        "late night",
        "early morning",
        "morning",
        "afternoon",
        "evening",
        "late night",
        "late night",
    ]


def test_timezone_reaches_the_agent(db_session, monkeypatch):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    seen = fake_run(monkeypatch, SendMessage(text="hey"))
    bot_chat.handle_user_message(m, "hi", db_session, tz="Europe/Paris")
    assert seen["input"].local_time.split(" ")[0] in {
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    }


def test_no_or_bad_timezone_sends_no_time(db_session, monkeypatch):
    m = make(db_session, "Catfish", {"reply_delay_seconds": 0})
    bot_chat.on_match(m, db_session)
    seen = fake_run(monkeypatch, SendMessage(text="hey"))
    bot_chat.handle_user_message(m, "hi", db_session)
    assert seen["input"].local_time == ""
    bot_chat.handle_user_message(m, "again", db_session, tz="Mars/Olympus")
    assert seen["input"].local_time == ""
