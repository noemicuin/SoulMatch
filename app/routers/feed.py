"""Feed and swipe routes."""
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlmodel import Session as DBSession

from app.models import User
from app.serializers import serialize_bot, serialize_match
from app.services import matchmaking
from app.services.auth import current_user, get_db

router = APIRouter()


@router.get("/feed")
def get_feed(
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    bots = matchmaking.get_feed(user, limit, db=db)
    return {"cards": [serialize_bot(b) for b in bots]}


@router.post("/swipes")
def post_swipe(
    body: dict = Body(...),
    user: User = Depends(current_user),
    db: DBSession = Depends(get_db),
):
    bot_id = body.get("bot_id")
    direction = body.get("direction")
    if isinstance(bot_id, bool) or not isinstance(bot_id, int):
        raise HTTPException(status_code=422, detail="bot_id must be a whole number.")
    bot = db.get(User, bot_id)
    # Bots, or the real partner in the same session (the couple match).
    partner_target = (
        bot is not None
        and bot.kind == "real"
        and bot.id != user.id
        and bot.session_id is not None
        and bot.session_id == user.session_id
    )
    if bot is None or (bot.kind != "bot" and not partner_target):
        raise HTTPException(status_code=404, detail="Unknown profile.")
    try:
        result = matchmaking.swipe(user, bot, direction, db=db)
    except matchmaking.SwipeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    payload: dict = {"matched": result.matched}
    if result.matched and result.match is not None:
        payload["match"] = serialize_match(result.match, bot)
    return payload
