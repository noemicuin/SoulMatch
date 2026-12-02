"""Bot chat: /ws/bot-chat/{match_id} and GET /matches/{match_id}/messages."""
import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, Message, User, get_engine
from app.services import bot_chat
from app.services.auth import COOKIE_NAME, current_user, get_db, read_user_id
from app.ws.bot_hub import hub

router = APIRouter()

MAX_LEN = 500
WS_UNAUTHENTICATED = 4401
WS_FORBIDDEN = 4403


def _clean(text: Any) -> str:
    if not isinstance(text, str):
        raise ValueError("Message must be text.")
    text = text.strip()
    if not text:
        raise ValueError("Message cannot be empty.")
    if len(text) > MAX_LEN:
        raise ValueError(f"Message must be at most {MAX_LEN} characters.")
    return text


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize(m: Message, bot_id: int) -> dict[str, Any]:
    return {
        "id": m.id,
        "channel": m.channel,
        "from": "bot" if m.sender_id == bot_id else ("user" if m.sender_id else "event"),
        "sender_id": m.sender_id,
        "text": m.text,
        "moment_type": m.moment_type,
        "created_at": m.created_at.isoformat(),
    }


def _payload(action: "bot_chat.BotAction") -> dict[str, Any]:
    p: dict[str, Any] = {"type": action.kind}
    if action.kind == "message":
        p.update(text=action.text, id=action.message_id, **{"from": "bot"})
    elif action.kind == "moment":
        p.update(moment_type=action.moment_type, text=action.text)
    return p


def _owned_match(db: DBSession, match_id: int, user_id: int) -> Match | None:
    match = db.get(Match, match_id)
    if match is None or match.user_id != user_id or match.status != "matched":
        return None
    return match


@router.websocket("/ws/bot-chat/{match_id}")
async def bot_chat_ws(websocket: WebSocket, match_id: int) -> None:
    user_id = read_user_id(websocket.cookies.get(COOKIE_NAME))
    with DBSession(get_engine()) as db:
        user = db.get(User, user_id) if user_id is not None else None
        signed_in = user is not None and user.kind == "real"
        owns = signed_in and _owned_match(db, match_id, user_id) is not None
    if not signed_in:
        await websocket.close(code=WS_UNAUTHENTICATED)
        return
    if not owns:
        await websocket.close(code=WS_FORBIDDEN)
        return

    await websocket.accept()
    hub.register(user_id, websocket)
    try:
        while True:
            try:
                data = await websocket.receive_json()
            except ValueError:
                await websocket.send_json({"type": "error", "error": "Invalid message."})
                continue
            try:
                text = _clean(data.get("text") if isinstance(data, dict) else None)
            except ValueError as exc:
                await websocket.send_json({"type": "error", "error": str(exc)})
                continue
            with DBSession(get_engine(), expire_on_commit=False) as db:
                match = _owned_match(db, match_id, user_id)
                if match is None:
                    await websocket.send_json({"type": "error", "error": "Chat not available."})
                    continue
                tz = data.get("tz") if isinstance(data, dict) else None
                actions = await asyncio.to_thread(bot_chat.handle_user_message, match, text, db, tz)
            for action in actions:
                hub.schedule(user_id, _payload(action), action.delay_seconds)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(user_id, websocket)


@router.get("/matches/{match_id}/messages")
def match_messages(
    match_id: int, user: User = Depends(current_user), db: DBSession = Depends(get_db)
) -> dict[str, Any]:
    from app.services import couple as couple_service

    match = db.get(Match, match_id)
    if match is None or match.user_id != user.id:
        raise HTTPException(status_code=403, detail="That chat does not belong to you.")
    if couple_service.partner_target(db, match) is not None:
        # Couple match: one shared conversation across both Match rows.
        rows = couple_service.couple_rows(db, match)
        return {
            "couple": True,
            "ghosted": False,
            "unmatched": False,
            "messages": [couple_service.serialize_couple_message(m, user.id) for m in rows],
        }
    bot_chat.recover_overdue(match, db)  # send an overdue reply / treat silence as ghosting
    rows = db.exec(
        select(Message)
        .where(
            Message.match_id == match_id,
            Message.channel.in_([bot_chat.BOT_CHANNEL, bot_chat.EVENT_CHANNEL]),
            Message.created_at <= _utc_now(),
        )
        .order_by(Message.created_at, Message.id)
    ).all()
    return {
        "ghosted": bool(match.ghosted),
        "unmatched": match.status == "unmatched",
        "messages": [_serialize(m, match.bot_id) for m in rows],
    }
