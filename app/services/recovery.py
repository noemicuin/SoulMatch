"""Startup recovery of bot replies (task 4.9).

Bot replies are persisted at decision time with ``created_at`` = due time, so a restart
cannot lose or duplicate one: pending replies stay in the table and history reveals them
once due. Startup therefore only runs ``bot_chat.recover_overdue`` for every matched chat
(idempotent) to cover a user message that has no stored decision yet.
"""
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, get_engine
from app.services import bot_chat


def recover_all() -> int:
    """Recover every matched chat; returns the number of chats that produced actions."""
    recovered = 0
    with DBSession(get_engine(), expire_on_commit=False) as db:
        ids = [m.id for m in db.exec(select(Match).where(Match.status == "matched")).all()]
        for match_id in ids:
            match = db.get(Match, match_id)
            if bot_chat.recover_overdue(match, db):
                recovered += 1
    return recovered
