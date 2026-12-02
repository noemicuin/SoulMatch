"""Bot Chat Engine (owned by Dev B).

Glue between the Behavior Director (what to do), the Reply Generator (what to say) and
the database. It never touches a WebSocket: it returns ``BotAction`` lists that the
WebSocket layer delivers.

Scheduling: a bot reply is stored immediately with ``created_at`` set to the moment it is
due (now + decided delay / session speed multiplier). Chat history is ordered by
``created_at`` and a reply that is not due yet is simply in the future, so it survives a
restart (see ``Message.created_at`` use in overdue-reply recovery, task 4.9).
Partner_Chat messages are never read here: history is limited to ``channel == "bot"``.
"""
import random
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional

from sqlmodel import Session as DBSession
from sqlmodel import select

from app.agents import runner as agent_runner
from app.agents.clock import describe_local_time
from app.agents.variety import pick_style
from app.agents.characters import build_character
from app.agents.schemas import AskForMoney, Ghost, HistoryItem, SendMessage, Unmatch
from app.config import get_settings
from app.models import Match, Message, Session as CoupleSession, User, get_engine
from app.services import behavior, reply_generator

BOT_CHANNEL = "bot"
EVENT_CHANNEL = "event"
MOMENT_GHOSTED = "ghosted"
MOMENT_MONEY = "money_requested"
MOMENT_UNMATCHED = "unmatched"

INITIAL_MOOD = "neutral"
INITIAL_INTEREST = 50.0
HISTORY_LIMIT = 50
TYPING_SECONDS_PER_CHAR = 0.04  # a 75 character reply adds about 3 seconds
JITTER_RANGE = (0.6, 1.8)
DISTRACTED_CHANCE = 0.12  # now and then the persona takes much longer to answer
DISTRACTED_FACTOR = 2.5
MAX_WAIT_SECONDS = 25.0


@dataclass
class BotAction:
    """One bot-side outcome: a message, typing indicator, delivery status or Moment."""
    kind: str  # message | typing | delivered | read | moment
    text: str | None = None
    delay_seconds: float = 0.0  # real seconds to wait before delivering (already scaled)
    moment_type: str | None = None
    message_id: int | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def _db(db: Optional[DBSession]) -> Iterator[DBSession]:
    if db is not None:
        yield db
    else:
        with DBSession(get_engine(), expire_on_commit=False) as own:
            yield own


def _speed(s: DBSession, match: Match) -> float:
    sess = s.get(CoupleSession, match.session_id)
    value = float(sess.speed_multiplier) if sess and sess.speed_multiplier else 1.0
    return value if value > 0 else 1.0


def _reply_wait(base_delay: float, speed: float, text: str = "") -> float:
    """Seconds before a bot reply shows: the persona's delay scaled by the session speed.
    With ``reply_jitter`` on it also gets a random factor, an occasional long pause, and
    typing time for the length of the text, capped at MAX_WAIT_SECONDS."""
    wait = max(0.0, base_delay) / speed
    if get_settings().reply_jitter:
        wait *= random.uniform(*JITTER_RANGE)
        if random.random() < DISTRACTED_CHANCE:
            wait *= DISTRACTED_FACTOR
        wait = min(MAX_WAIT_SECONDS, wait + len(text) * TYPING_SECONDS_PER_CHAR)
    return wait


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _history(s: DBSession, match_id: int) -> list[Message]:
    rows = s.exec(
        select(Message)
        .where(Message.match_id == match_id, Message.channel == BOT_CHANNEL)
        .order_by(Message.created_at, Message.id)
    ).all()
    return list(rows)[-HISTORY_LIMIT:]


def _state(match: Match) -> dict:
    return {
        "mood": match.mood,
        "interest_level": match.interest_level if match.interest_level is not None else INITIAL_INTEREST,
        "turn_count": match.turn_count or 0,
        "ghosted": bool(match.ghosted),
        "money_requested": bool(match.money_requested),
    }


def _directive(bot: User) -> dict:
    d = dict(bot.agentic_directive or {})
    if bot.archetype:
        d["archetype"] = bot.archetype
    return d


def _interest_after(current: float, text: str) -> float:
    """Heuristic: longer messages and questions raise interest, very short ones lower it."""
    length = len(text.strip())
    delta = min(length // 20, 5) + 3 * min(text.count("?"), 2)
    if length < 5:
        delta -= 3
    return float(max(0, min(100, current + delta)))


def _add_moment(s: DBSession, match: Match, moment_type: str, text: str,
                created_at: Optional[datetime] = None) -> bool:
    """Create a Moment unless this Match already has one of that type."""
    existing = s.exec(
        select(Message).where(
            Message.match_id == match.id,
            Message.channel == EVENT_CHANNEL,
            Message.moment_type == moment_type,
        )
    ).first()
    if existing:
        return False
    s.add(Message(channel=EVENT_CHANNEL, sender_id=None, match_id=match.id,
                  session_id=match.session_id, text=text, moment_type=moment_type,
                  created_at=created_at or _now()))
    return True


_MOMENT_TEXT = {
    MOMENT_GHOSTED: "You've been ghosted.",
    MOMENT_MONEY: "They asked you for money.",
    MOMENT_UNMATCHED: "They unmatched you.",
}


def _sync(target: Match, source: Match) -> None:
    for name in ("status", "mood", "interest_level", "turn_count", "ghosted", "money_requested",
                 "last_user_message_at"):
        setattr(target, name, getattr(source, name))


def _agent_history(s: DBSession, row: Match, latest_text: str) -> list[HistoryItem]:
    """Bot-channel history for the agent, oldest first, without the message being answered."""
    rows = _history(s, row.id)
    if rows and rows[-1].sender_id == row.user_id and rows[-1].text == latest_text:
        rows = rows[:-1]
    return [HistoryItem(speaker="user" if m.sender_id == row.user_id else "you", text=m.text)
            for m in rows]


def _agent_actions(
    s: DBSession, row: Match, bot: User, text: str, now: datetime, tz: Optional[str] = None
) -> list[BotAction] | None:
    """Let the persona agent act on the user's message. None means: use the scripted path."""
    user = s.get(User, row.user_id)
    turn_input = agent_runner.build_turn_input(
        user=user, history=_agent_history(s, row, text), turn_count=row.turn_count or 0,
        interest=row.interest_level if row.interest_level is not None else INITIAL_INTEREST,
        money_requested=bool(row.money_requested), message=text,
        local_time=describe_local_time(tz, now),
        style_hint=pick_style(build_character(bot).archetype))
    result = agent_runner.run_turn(bot=bot, match=row, user=user, turn_input=turn_input,
                                   money_requested=bool(row.money_requested),
                                   ghosted=bool(row.ghosted))
    s.add(result.row)
    decision = result.decision
    if decision is None:
        return None
    reply_text = (
        decision.text
        if isinstance(decision, SendMessage)
        else decision.render()
        if isinstance(decision, AskForMoney)
        else decision.parting_message
        if isinstance(decision, Unmatch)
        else ""
    )
    total = _reply_wait(build_character(bot).reply_delay_seconds, _speed(s, row), reply_text)
    due = now + timedelta(seconds=total)
    # The model already took some of that time, so only wait for the rest.
    wait = max(0.0, total - (_now() - now).total_seconds())
    actions: list[BotAction] = []

    def store(reply: str) -> None:
        msg = Message(channel=BOT_CHANNEL, sender_id=bot.id, match_id=row.id,
                      session_id=row.session_id, text=reply, created_at=due)
        s.add(msg)
        s.flush()
        actions.append(BotAction("typing"))
        actions.append(BotAction("message", text=reply, delay_seconds=wait, message_id=msg.id))

    if isinstance(decision, Ghost):
        first_time = not row.ghosted
        row.ghosted = True
        actions += [BotAction("delivered"), BotAction("read", delay_seconds=wait)]
        if first_time and _add_moment(s, row, MOMENT_GHOSTED, _MOMENT_TEXT[MOMENT_GHOSTED]):
            actions.append(BotAction("moment", moment_type=MOMENT_GHOSTED, text=_MOMENT_TEXT[MOMENT_GHOSTED]))
    elif isinstance(decision, SendMessage):
        store(decision.text)
    elif isinstance(decision, AskForMoney):
        store(decision.render())
        row.money_requested = True
        if _add_moment(s, row, MOMENT_MONEY, _MOMENT_TEXT[MOMENT_MONEY], created_at=due):
            actions.append(BotAction("moment", moment_type=MOMENT_MONEY,
                                     text=_MOMENT_TEXT[MOMENT_MONEY], delay_seconds=wait))
    elif isinstance(decision, Unmatch):
        if decision.parting_message:
            store(decision.parting_message)
        row.status = "unmatched"
        if _add_moment(s, row, MOMENT_UNMATCHED, _MOMENT_TEXT[MOMENT_UNMATCHED], created_at=due):
            actions.append(BotAction("moment", moment_type=MOMENT_UNMATCHED,
                                     text=_MOMENT_TEXT[MOMENT_UNMATCHED], delay_seconds=wait))
    return actions


def _agent_opener(s: DBSession, row: Match, bot: User) -> Optional[str]:
    """First message written by the persona agent, personalised to the user's profile.
    None means the run failed and the caller uses a scripted opener."""
    user = s.get(User, row.user_id)
    turn_input = agent_runner.build_turn_input(
        user=user, history=[], turn_count=0, interest=INITIAL_INTEREST, money_requested=False,
        message="", is_opener=True)
    result = agent_runner.run_turn(bot=bot, match=row, user=user, turn_input=turn_input,
                                   money_requested=False)
    s.add(result.row)
    decision = result.decision
    return decision.text if isinstance(decision, SendMessage) else None


def on_match(match: Match, db: Optional[DBSession] = None) -> list[BotAction]:
    """Initialise Conversation_State on the Match and store the persona's opener."""
    with _db(db) as s:
        row = s.get(Match, match.id)
        bot = s.get(User, row.bot_id)
        if row.turn_count is None:
            row.mood = INITIAL_MOOD
            row.interest_level = INITIAL_INTEREST
            row.turn_count = 0
            row.ghosted = False
            row.money_requested = False
            s.add(row)
        actions: list[BotAction] = []
        if not _history(s, row.id):  # opener only once
            text = _agent_opener(s, row, bot) if get_settings().reply_mode == "agent" else None
            if not text:
                text = reply_generator.generate_reply(bot, "opener", _state(row), [])
            if text:
                msg = Message(channel=BOT_CHANNEL, sender_id=bot.id, match_id=row.id,
                              session_id=row.session_id, text=text)
                s.add(msg)
                s.flush()
                actions.append(BotAction("message", text=text, delay_seconds=0.0, message_id=msg.id))
        s.commit()
        if row is not match:
            _sync(match, row)
        return actions


def handle_user_message(
    match: Match, text: str, db: Optional[DBSession] = None, tz: Optional[str] = None
) -> list[BotAction]:
    """Process a user message: store it, update state, let the Behavior Director pick the
    action and the Reply Generator supply text. Returns the actions to deliver."""
    with _db(db) as s:
        row = s.get(Match, match.id)
        bot = s.get(User, row.bot_id)
        now = _now()

        if row.turn_count is None:  # defensive: chat without on_match
            row.mood, row.interest_level = INITIAL_MOOD, INITIAL_INTEREST
            row.turn_count, row.ghosted, row.money_requested = 0, False, False

        s.add(Message(channel=BOT_CHANNEL, sender_id=row.user_id, match_id=row.id,
                      session_id=row.session_id, text=text, created_at=now))
        row.turn_count = (row.turn_count or 0) + 1
        row.interest_level = _interest_after(
            row.interest_level if row.interest_level is not None else INITIAL_INTEREST, text)
        row.last_user_message_at = now
        s.add(row)

        if row.status == "matched" and not row.ghosted and get_settings().reply_mode == "agent":
            agent_actions = _agent_actions(s, row, bot, text, now, tz)
            if agent_actions is not None:
                s.add(row)
                s.commit()
                if row is not match:
                    _sync(match, row)
                return agent_actions
        decision = behavior.decide(_directive(bot), _state(row), text)
        speed = _speed(s, row)
        wait = _reply_wait(decision.delay_seconds, speed)
        actions: list[BotAction] = []

        if not decision.reply:
            first_time = not row.ghosted
            row.ghosted = True
            actions += [BotAction("delivered"), BotAction("read", delay_seconds=wait)]
            if first_time and _add_moment(s, row, MOMENT_GHOSTED, _MOMENT_TEXT[MOMENT_GHOSTED]):
                actions.append(BotAction("moment", moment_type=MOMENT_GHOSTED,
                                         text=_MOMENT_TEXT[MOMENT_GHOSTED]))
            s.commit()
            if row is not match:
                _sync(match, row)
            return actions

        history = _history(s, row.id)
        reply = reply_generator.generate_reply(bot, decision.action, _state(row), history)
        if reply:
            wait = _reply_wait(decision.delay_seconds, speed, reply)
            due = now + timedelta(seconds=wait)
            msg = Message(channel=BOT_CHANNEL, sender_id=bot.id, match_id=row.id,
                          session_id=row.session_id, text=reply, created_at=due)
            s.add(msg)
            s.flush()
            actions.append(BotAction("typing"))
            actions.append(BotAction("message", text=reply, delay_seconds=wait, message_id=msg.id))
            if decision.ask_for_money:
                row.money_requested = True
                if _add_moment(s, row, MOMENT_MONEY, _MOMENT_TEXT[MOMENT_MONEY],
                                                  created_at=due):
                    actions.append(BotAction("moment", moment_type=MOMENT_MONEY,
                                             text=_MOMENT_TEXT[MOMENT_MONEY], delay_seconds=wait))
        s.add(row)
        s.commit()
        if row is not match:
            _sync(match, row)
        return actions


def recover_overdue(match: Match, db: Optional[DBSession] = None) -> list[BotAction]:
    """Recover a reply decision that was lost (task 4.9, Requirements 12.4-12.6).

    Replies are stored with ``created_at`` = due time in the same commit as the user
    message, so a restart normally loses nothing: history shows the reply once due. This
    handles the remaining case, an unanswered user message (``last_user_message_at`` is
    newer than the last Bot Message). The Behavior Director is deterministic, so the
    decision is re-run: a reply is stored dated user message time + delay (visible at
    once when that has passed, else still pending); a decided silence is ghosting.
    Idempotent: storing the reply (or the ghosted flag and Moment) makes later calls
    no-ops, so a reply is never duplicated."""
    with _db(db) as s:
        row = s.get(Match, match.id)
        if row is None or row.status != "matched":
            return []
        last_user = s.exec(
            select(Message).where(Message.match_id == row.id, Message.channel == BOT_CHANNEL,
                                  Message.sender_id == row.user_id)
            .order_by(Message.created_at.desc(), Message.id.desc())).first()
        if last_user is None:
            return []
        answered = s.exec(
            select(Message).where(Message.match_id == row.id, Message.channel == BOT_CHANNEL,
                                  Message.sender_id == row.bot_id,
                                  Message.created_at >= last_user.created_at)).first()
        if answered is not None:
            return []
        bot = s.get(User, row.bot_id)
        sent_at = _aware(last_user.created_at)
        decision = behavior.decide(_directive(bot), _state(row), last_user.text)
        actions: list[BotAction] = []
        if not decision.reply:
            if not row.ghosted:
                row.ghosted = True
                s.add(row)
            if _add_moment(s, row, MOMENT_GHOSTED, _MOMENT_TEXT[MOMENT_GHOSTED]):
                actions.append(BotAction("moment", moment_type=MOMENT_GHOSTED,
                                         text=_MOMENT_TEXT[MOMENT_GHOSTED]))
        else:
            due = sent_at + timedelta(seconds=max(0.0, decision.delay_seconds) / _speed(s, row))
            reply = reply_generator.generate_reply(bot, decision.action, _state(row), _history(s, row.id))
            if reply:
                msg = Message(channel=BOT_CHANNEL, sender_id=bot.id, match_id=row.id,
                              session_id=row.session_id, text=reply, created_at=due)
                s.add(msg)
                s.flush()
                actions.append(BotAction("message", text=reply, message_id=msg.id,
                                         delay_seconds=max(0.0, (due - _now()).total_seconds())))
                if decision.ask_for_money:
                    row.money_requested = True
                    s.add(row)
                    _add_moment(s, row, MOMENT_MONEY, _MOMENT_TEXT[MOMENT_MONEY], created_at=due)
        s.commit()
        if row is not match:
            _sync(match, row)
        return actions
