"""An unmatched match stays readable but closed: list tag, no chat form, no websocket."""

from datetime import UTC, datetime, timedelta

from sqlmodel import Session as DBSession

from app.models import Match, Message
from tests.test_chat_page import _match, client  # noqa: F401  (client is a pytest fixture)


def _unmatch(engine, mid, bot_id, moment_due):
    now = datetime.now(UTC)
    with DBSession(engine) as s:
        m = s.get(Match, mid)
        m.status = "unmatched"
        s.add(m)
        s.add(
            Message(
                channel="bot",
                sender_id=bot_id,
                match_id=mid,
                text="take care",
                created_at=now - timedelta(minutes=2),
            )
        )
        when = now - timedelta(minutes=1) if moment_due else now + timedelta(hours=1)
        s.add(
            Message(
                channel="event",
                match_id=mid,
                text="They unmatched you.",
                moment_type="unmatched",
                created_at=when,
            )
        )
        s.commit()


def test_matches_list_shows_unmatched_tag(client, engine):  # noqa: F811
    mid, bot_id, _ = _match(client, engine)
    _unmatch(engine, mid, bot_id, moment_due=True)
    page = client.get("/my-matches").text
    assert f"/chat/{mid}" in page and 'data-status="unmatched"' in page


def test_closed_chat_hides_form_once_moment_is_due(client, engine):  # noqa: F811
    mid, bot_id, _ = _match(client, engine)
    _unmatch(engine, mid, bot_id, moment_due=True)
    r = client.get(f"/chat/{mid}")
    assert r.status_code == 200
    assert 'data-closed="true"' in r.text and "take care" in r.text and "They unmatched you." in r.text
    assert 'id="chat-form" autocomplete="off" hidden' in r.text


def test_chat_stays_open_until_unmatch_moment_is_due(client, engine):  # noqa: F811
    mid, bot_id, _ = _match(client, engine)
    _unmatch(engine, mid, bot_id, moment_due=False)
    r = client.get(f"/chat/{mid}")
    assert 'data-closed="false"' in r.text and "take care" in r.text
