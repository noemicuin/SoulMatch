"""Partner chat: /ws/partner, GET /partner/history, POST /partner/share-excerpt."""
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import Match, Message, User, get_engine
from app.routers.pages import page_user, templates
from app.services.auth import COOKIE_NAME, current_user, get_db, read_user_id
from app.ws.partner_hub import hub

router = APIRouter()

MAX_LEN = 500


class PartnerChatError(Exception):
    pass


def _clean(text: Any) -> str:
    if not isinstance(text, str):
        raise PartnerChatError("Message must be text.")
    text = text.strip()
    if not text:
        raise PartnerChatError("Message cannot be empty.")
    if len(text) > MAX_LEN:
        raise PartnerChatError(f"Message must be at most {MAX_LEN} characters.")
    return text


def _other_user(db: DBSession, user: User) -> User:
    """The other Real_User of the sender's Session; raises if the Session is not full."""
    if user.session_id is None:
        raise PartnerChatError("You are not in a session.")
    users = db.exec(
        select(User).where(User.session_id == user.session_id, User.kind == "real")
    ).all()
    others = [u for u in users if u.id != user.id]
    if len(users) != 2 or len(others) != 1:
        raise PartnerChatError("Your partner has not joined yet.")
    return others[0]


def _serialize(m: Message) -> dict[str, Any]:
    return {
        "id": m.id,
        "sender_id": m.sender_id,
        "text": m.text,
        "created_at": m.created_at.isoformat(),
        "is_shared_excerpt": m.is_shared_excerpt,
    }


async def _store_and_deliver(
    db: DBSession, user: User, text: str, is_shared_excerpt: bool = False
) -> Message:
    other = _other_user(db, user)
    msg = Message(
        channel="partner",
        sender_id=user.id,
        session_id=user.session_id,
        text=text,
        is_shared_excerpt=is_shared_excerpt,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    payload = {"type": "message", **_serialize(msg)}
    await hub.send_to_user(other.id, payload)
    return msg


@router.websocket("/ws/partner")
async def partner_ws(websocket: WebSocket) -> None:
    user_id = read_user_id(websocket.cookies.get(COOKIE_NAME))
    with DBSession(get_engine()) as db:
        user = db.get(User, user_id) if user_id is not None else None
        valid = user is not None and user.kind == "real"
    if not valid:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    uid = user_id
    hub.register(uid, websocket)
    try:
        while True:
            try:
                data = await websocket.receive_json()
            except ValueError:
                await websocket.send_json({"type": "error", "error": "Invalid message."})
                continue
            try:
                text = _clean(data.get("text") if isinstance(data, dict) else None)
                # Short-lived DB session per message; no connection held while idle.
                with DBSession(get_engine()) as db:
                    sender = db.get(User, uid)
                    msg = await _store_and_deliver(db, sender, text)
                    payload = {"type": "message", **_serialize(msg)}
            except PartnerChatError as exc:
                await websocket.send_json({"type": "error", "error": str(exc)})
                continue
            # Echo to the sender's own connections so every tab stays in sync.
            await hub.send_to_user(uid, payload)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(uid, websocket)


@router.get("/partner/history")
def partner_history(
    user: User = Depends(current_user), db: DBSession = Depends(get_db)
) -> dict[str, Any]:
    if user.session_id is None:
        return {"messages": []}
    rows = db.exec(
        select(Message)
        .where(Message.channel == "partner", Message.session_id == user.session_id)
        .order_by(Message.created_at, Message.id)
    ).all()
    return {"messages": [_serialize(m) for m in rows]}


class ShareExcerpt(BaseModel):
    match_id: int
    text: str


@router.post("/partner/share-excerpt")
async def share_excerpt(
    body: ShareExcerpt, user: User = Depends(current_user), db: DBSession = Depends(get_db)
) -> dict[str, Any]:
    match: Optional[Match] = db.get(Match, body.match_id)
    if match is None or match.user_id != user.id:
        raise HTTPException(status_code=403, detail="That chat does not belong to you.")
    try:
        text = _clean(body.text)
        msg = await _store_and_deliver(db, user, text, is_shared_excerpt=True)
    except PartnerChatError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    payload = _serialize(msg)
    await hub.send_to_user(user.id, {"type": "message", **payload})
    return payload


@router.get("/partner", response_class=HTMLResponse)
def partner_page(
    request: Request, user: User = Depends(page_user), db: DBSession = Depends(get_db)
) -> HTMLResponse:
    partner: Optional[User] = None
    if user.session_id is not None:
        others = db.exec(
            select(User).where(
                User.session_id == user.session_id, User.kind == "real", User.id != user.id
            )
        ).all()
        partner = others[0] if others else None
    return templates.TemplateResponse(
        request,
        "partner.html",
        {"user": user, "partner": partner, "partner_joined": partner is not None, "nav": True},
    )
