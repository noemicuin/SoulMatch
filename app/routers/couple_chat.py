"""Couple match chat: /ws/couple-chat/{match_id}.

Two real users who matched with each other (the "what if we'd met on an app"
experience) chat here. No agent, no delay: messages relay live, plus a typing
indicator when the partner is typing.
"""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlmodel import Session as DBSession

from app.models import Match, User, get_engine
from app.services import couple as couple_service
from app.services.auth import COOKIE_NAME, current_user, get_db, read_user_id
from app.ws.couple_hub import hub

router = APIRouter()

WS_UNAUTHENTICATED = 4401
WS_FORBIDDEN = 4403


def _owned_partner_match(db: DBSession, match_id: int, user: User) -> Match | None:
    match = db.get(Match, match_id)
    if match is None or match.user_id != user.id or match.status != "matched":
        return None
    if couple_service.partner_target(db, match) is None:
        return None
    return match


def _couple_payload(
    msg: Any, viewer_id: int, kind: str = "message", **extra: Any
) -> dict[str, Any]:
    data = couple_service.serialize_couple_message(msg, viewer_id)
    data["type"] = kind
    data.update(extra)
    return data


@router.websocket("/ws/couple-chat/{match_id}")
async def couple_chat_ws(websocket: WebSocket, match_id: int) -> None:
    user_id = read_user_id(websocket.cookies.get(COOKIE_NAME))
    with DBSession(get_engine()) as db:
        user = db.get(User, user_id) if user_id is not None else None
        signed_in = user is not None and user.kind == "real"
        owns = signed_in and _owned_partner_match(db, match_id, user) is not None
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
            if not isinstance(data, dict):
                await websocket.send_json({"type": "error", "error": "Invalid message."})
                continue
            if data.get("typing"):
                # Relay the typing indicator to the partner.
                with DBSession(get_engine()) as db:
                    match = _owned_partner_match(db, match_id, db.get(User, user_id))
                if match is not None:
                    await hub.send_to_user(
                        match.bot_id, {"type": "typing"}
                    )
                continue
            try:
                text = couple_service.clean_text(data.get("text"))
            except couple_service.CoupleMatchError as exc:
                await websocket.send_json({"type": "error", "error": str(exc)})
                continue
            with DBSession(get_engine(), expire_on_commit=False) as db:
                sender = db.get(User, user_id)
                match = db.get(Match, match_id)
                if match is None or couple_service.partner_target(db, match) is None:
                    await websocket.send_json({"type": "error", "error": "Chat not available."})
                    continue
                msg = couple_service.store_message(db, sender, match, text)
            # Each side gets the message in their own perspective.
            await hub.send_to_user(user_id, _couple_payload(msg, user_id))
            await hub.send_to_user(match.bot_id, _couple_payload(msg, match.bot_id))
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(user_id, websocket)


class ShareExcerpt(BaseModel):
    match_id: int
    text: str


@router.post("/couple/share-excerpt")
async def share_excerpt(
    body: ShareExcerpt, user: User = Depends(current_user), db: DBSession = Depends(get_db)
) -> dict[str, Any]:
    """Share an excerpt of a bot chat into the chat with the partner (needs a mutual match)."""
    try:
        msg, mine = couple_service.share_excerpt(db, user, body.match_id, body.text)
    except couple_service.CoupleMatchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await hub.send_to_user(user.id, _couple_payload(msg, user.id))
    await hub.send_to_user(mine.bot_id, _couple_payload(msg, mine.bot_id))
    return {"ok": True, "partner_match_id": mine.id, "message": couple_service.serialize_couple_message(msg, user.id)}
