"""SQLModel tables: User, Match, Message, Session (the agreed four-table contract) plus AgentRun (LLM trace log).

Note: the `Session` table class here is the couple session, not a DB session.
Import `sqlmodel.Session` under another name (e.g. `DBSession`) where both are needed.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlalchemy.engine import Engine
from sqlmodel import Field, SQLModel, create_engine

from app.config import get_settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Session(SQLModel, table=True):
    """The couple. At most two real users; `active` once both have joined."""

    __tablename__ = "session"
    __table_args__ = (UniqueConstraint("join_code", name="uq_session_join_code"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    join_code: str = Field(index=True)
    status: str = Field(default="open")  # open | active
    speed_multiplier: float = Field(default=60.0)
    created_at: datetime = Field(default_factory=_now)


class User(SQLModel, table=True):
    """Real users and bot personas."""

    __tablename__ = "user"

    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str = Field(default="real", index=True)  # real | bot
    display_name: str
    created_at: datetime = Field(default_factory=_now)

    # Profile (both kinds)
    age: int
    gender: str
    looking_for: str
    bio: str = Field(default="")
    interests: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    avatar: Optional[str] = Field(default=None)

    # Real users only (null for bots)
    session_id: Optional[int] = Field(default=None, foreign_key="session.id", index=True)
    role: Optional[str] = Field(default=None)  # creator | partner

    # Bot-only, nullable, hidden (never returned to clients)
    persona_id: Optional[str] = Field(default=None, unique=True, index=True)  # stable seed id
    personality: Optional[str] = Field(default=None)
    speaking_style: Optional[str] = Field(default=None)
    archetype: Optional[str] = Field(default=None)  # Catfish | Ghoster | Dry_Texter (same strings as persona_schema.Archetype values)
    likes_back: Optional[bool] = Field(default=None)
    agentic_directive: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    script_bank: Optional[dict[str, list[str]]] = Field(default=None, sa_column=Column(JSON, nullable=True))


class Match(SQLModel, table=True):
    """One row per (real user, bot) pair: swipe, match, and conversation state."""

    __tablename__ = "match"
    __table_args__ = (UniqueConstraint("user_id", "bot_id", name="uq_match_user_bot"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="session.id", index=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    bot_id: int = Field(foreign_key="user.id", index=True)

    # Swipe and match
    status: str = Field(default="passed")  # passed | liked | matched | unmatched
    swiped_at: datetime = Field(default_factory=_now)
    matched_at: Optional[datetime] = Field(default=None)

    # Conversation state (null until matched)
    mood: Optional[str] = Field(default=None)
    interest_level: Optional[float] = Field(default=None)
    turn_count: Optional[int] = Field(default=None)
    ghosted: Optional[bool] = Field(default=None)
    money_requested: Optional[bool] = Field(default=None)
    last_user_message_at: Optional[datetime] = Field(default=None)


class Message(SQLModel, table=True):
    """Bot chat, partner chat, and Moments (event channel)."""

    __tablename__ = "message"

    id: Optional[int] = Field(default=None, primary_key=True)
    channel: str = Field(index=True)  # bot | partner | event
    sender_id: Optional[int] = Field(default=None, foreign_key="user.id")  # null for events
    match_id: Optional[int] = Field(default=None, foreign_key="match.id", index=True)
    session_id: Optional[int] = Field(default=None, foreign_key="session.id", index=True)
    text: str
    created_at: datetime = Field(default_factory=_now)
    is_shared_excerpt: bool = Field(default=False)  # partner channel only
    moment_type: Optional[str] = Field(default=None)  # event channel: ghosted | money_requested | unmatched


class AgentRun(SQLModel, table=True):
    """One persona-agent run (one user message). Searchable log that joins to Match/User.
    ``run_id`` is also attached to the Phoenix trace as metadata, so a row here can be
    found in the trace UI and the other way round."""
    __tablename__ = "agent_run"

    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(index=True, unique=True)
    created_at: datetime = Field(default_factory=_now, index=True)
    match_id: Optional[int] = Field(default=None, foreign_key="match.id", index=True)
    session_id: Optional[int] = Field(default=None, foreign_key="session.id", index=True)
    bot_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    persona_id: Optional[str] = Field(default=None, index=True)
    archetype: Optional[str] = Field(default=None, index=True)
    model: str = Field(default="")
    turn_count: Optional[int] = Field(default=None)
    user_message: str = Field(default="")
    # message | money_ask | unmatch | ghost | none (run failed, scripted fallback used)
    action: str = Field(default="none", index=True)
    final_text: Optional[str] = Field(default=None)
    # [{"name": ..., "arguments": {...}, "output": ...}, ...] in call order
    tool_calls: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    fallback_used: bool = Field(default=False, index=True)
    error: Optional[str] = Field(default=None)
    input_tokens: int = Field(default=0)
    output_tokens: int = Field(default=0)
    latency_ms: int = Field(default=0)


_engine: Optional[Engine] = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = get_settings().database_url
        kwargs: dict[str, Any] = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            prefix = "sqlite:///"
            if url.startswith(prefix) and url != prefix + ":memory:":
                Path(url[len(prefix):]).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, **kwargs)
    return _engine


def create_db_and_tables() -> None:
    """Create all tables if missing. Called from app startup."""
    SQLModel.metadata.create_all(get_engine())
