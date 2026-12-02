"""HTML pages: onboarding, swipe feed (HTMX fragments), match screen, matches list.

Pages call the services directly. Pages that need a signed-in user redirect to
the onboarding page when the signed cookie is missing or invalid.
"""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session as DBSession

from sqlmodel import select
from app.models import Match, Message, Session, User
from app.serializers import serialize_bot, serialize_match
from app.services import bot_chat, matchmaking, uploads
from app.services import session as session_service
from app.services.auth import COOKIE_NAME, current_user, get_db, issue_cookie, read_user_id
from app.services.profile import ProfileValidationError, validate_profile

router = APIRouter()

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
templates.env.autoescape = True

ONBOARDING_URL = "/onboarding"


def page_user(request: Request, db: DBSession = Depends(get_db)) -> User:
    """Like `current_user`, but redirects to onboarding instead of returning 401."""
    user_id = read_user_id(request.cookies.get(COOKIE_NAME))
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or user.kind != "real":
        raise HTTPException(status_code=303, headers={"Location": ONBOARDING_URL})
    return user


def _render(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def _next_card(user: User, db: DBSession) -> Optional[dict]:
    cards = matchmaking.get_feed(user, 1, db=db)
    return serialize_bot(cards[0]) if cards else None


# ---------------------------------------------------------------- onboarding

@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: DBSession = Depends(get_db)):
    user_id = read_user_id(request.cookies.get(COOKIE_NAME))
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or user.kind != "real":
        return RedirectResponse(ONBOARDING_URL, status_code=303)
    return RedirectResponse("/browse", status_code=303)


@router.get("/onboarding", response_class=HTMLResponse)
def onboarding_page(request: Request, mode: str = "", code: str = ""):
    """Optionally arrive pre-set to join mode with a code (the welcome-page recovery path)."""
    form = {"mode": mode or "create", "join_code": code or ""}
    return _render(request, "onboarding.html", form=form, error=None, nav=False)


@router.post("/onboarding", response_class=HTMLResponse)
async def onboarding_submit(
    request: Request,
    mode: str = Form("create"),
    join_code: str = Form(""),
    display_name: str = Form(""),
    age: str = Form(""),
    gender: str = Form(""),
    looking_for: str = Form(""),
    bio: str = Form(""),
    interests: str = Form(""),
    confirm_18: Optional[str] = Form(None),
    confirm_ai: Optional[str] = Form(None),
    photo: Optional[UploadFile] = File(None),
    db: DBSession = Depends(get_db),
):
    form = {
        "mode": mode, "join_code": join_code, "display_name": display_name, "age": age,
        "gender": gender, "looking_for": looking_for, "bio": bio, "interests": interests,
        "confirm_18": bool(confirm_18), "confirm_ai": bool(confirm_ai),
    }

    def fail(message: str):
        return _render(request, "onboarding.html", status_code=422, form=form, error=message, nav=False)

    if not confirm_18:
        return fail("Please confirm that you are 18 or older.")
    if not confirm_ai:
        return fail("Please acknowledge that all matches are simulated AI personas.")
    raw = {
        "display_name": display_name, "age": age, "gender": gender, "looking_for": looking_for,
        "bio": bio, "interests": [i.strip() for i in interests.split(",") if i.strip()],
    }
    saved_photo: Optional[str] = None
    try:
        profile = validate_profile(raw)
        if mode == "join" and not join_code.strip():
            return fail("Enter the join code from your partner.")
        data = await _read_upload(photo)
        if data:
            saved_photo = uploads.save_photo(data)
            profile["avatar"] = saved_photo
            await asyncio.to_thread(uploads.describe_and_store, saved_photo)
        if mode == "join":
            _, user = session_service.join_session(join_code, profile, db=db)
        else:
            _, user = session_service.create_session(profile, db=db)
    except (session_service.SessionError, ProfileValidationError, uploads.UploadError) as exc:
        uploads.delete_photo(saved_photo)  # nothing was created, so drop the file again
        return fail(str(exc))
    response = RedirectResponse("/welcome", status_code=303)
    issue_cookie(response, user.id)
    return response


async def _read_upload(photo: Optional[UploadFile]) -> bytes:
    """Bytes of an optional uploaded file, read with a size cap. Empty when nothing was chosen."""
    if photo is None or not photo.filename:
        return b""
    data = await photo.read(uploads.MAX_BYTES + 1)
    if len(data) > uploads.MAX_BYTES:
        raise uploads.UploadError("The photo is too large. The limit is 8 MB.")
    return data


@router.get("/welcome", response_class=HTMLResponse)
def welcome_page(request: Request, user: User = Depends(page_user), db: DBSession = Depends(get_db)):
    session = db.get(Session, user.session_id)
    join_error = request.query_params.get("error", "")
    return _render(
        request, "welcome.html", user=user, me=serialize_bot(user),
        join_code=session.join_code if session else "",
        status=session.status if session else "open",
        can_leave=bool(session and session.status == "open"), join_error=join_error,
        photo_error=request.query_params.get("photo_error", ""), nav=True,
    )


@router.post("/welcome/photo")
async def welcome_photo(
    photo: Optional[UploadFile] = File(None),
    user: User = Depends(page_user),
    db: DBSession = Depends(get_db),
):
    """Upload or replace the signed-in user's profile photo."""
    try:
        data = await _read_upload(photo)
        if not data:
            raise uploads.UploadError("Choose a photo first.")
        new_avatar = uploads.save_photo(data)
        await asyncio.to_thread(uploads.describe_and_store, new_avatar)
    except uploads.UploadError as exc:
        from urllib.parse import quote

        return RedirectResponse(f"/welcome?photo_error={quote(str(exc))}", status_code=303)
    old = user.avatar
    user.avatar = new_avatar
    db.add(user)
    db.commit()
    uploads.delete_photo(old)
    return RedirectResponse("/welcome", status_code=303)


@router.post("/welcome/photo/remove")
def welcome_photo_remove(user: User = Depends(page_user), db: DBSession = Depends(get_db)):
    old = user.avatar
    user.avatar = None
    db.add(user)
    db.commit()
    uploads.delete_photo(old)
    return RedirectResponse("/welcome", status_code=303)


@router.post("/welcome/join", response_class=HTMLResponse)
async def welcome_join(
    request: Request,
    join_code: str = Form(""),
    user: User = Depends(page_user),
    db: DBSession = Depends(get_db),
):
    """Recovery: onboarded on your own, meant to join your partner's session.

    Entering the partner's code moves this user (profile kept) into their
    session, drops the empty session, and goes straight to browsing.
    """
    code = (join_code or "").strip().upper()
    if not code:
        return RedirectResponse(
            "/welcome?error=Enter+the+join+code+your+partner+shared.", status_code=303
        )
    try:
        session_service.transfer_user(user.id, code, db)
    except session_service.SessionError as exc:
        from urllib.parse import quote

        return RedirectResponse(
            "/welcome?error=" + quote(str(exc)), status_code=303
        )
    return RedirectResponse("/browse", status_code=303)


# ---------------------------------------------------------------------- feed

@router.get("/browse", response_class=HTMLResponse)
def browse_page(request: Request, user: User = Depends(page_user), db: DBSession = Depends(get_db)):
    from app.services import couple as couple_service

    pending = None
    partner = couple_service.partner_of(db, user)
    if partner is not None:
        row = couple_service.match_row(db, user.id, partner.id)
        if row is not None and row.status == "matched":
            # Show "It's a match!" once, when the partner completed the mutual
            # match while this user was away. The browser remembers the dismiss.
            pending = {"match": serialize_match(row, partner), "partner": serialize_bot(partner)}
    return _render(
        request, "feed.html", card=_next_card(user, db), nav=True, pending_match=pending,
    )


@router.post("/browse/swipe", response_class=HTMLResponse)
def swipe_action(
    request: Request,
    bot_id: int = Form(...),
    direction: str = Form(...),
    user: User = Depends(page_user),
    db: DBSession = Depends(get_db),
):
    """HTMX fragment: the match screen on a match, otherwise just the next card."""
    target = db.get(User, bot_id)
    if target is not None and target.kind in ("bot", "real"):
        try:
            result = matchmaking.swipe(user, target, direction, db=db)
        except matchmaking.SwipeError:
            result = None  # repeat or invalid swipe: show the next card without comment
        if result is not None and result.matched and result.match is not None:
            return _render(
                request, "_match_screen.html", match=serialize_match(result.match, target),
                bot=serialize_bot(target),
            )
    return _render(request, "_card.html", card=_next_card(user, db))


# ------------------------------------------------------------------- matches

@router.get("/my-matches", response_class=HTMLResponse)
def matches_page(request: Request, user: User = Depends(page_user), db: DBSession = Depends(get_db)):
    items = []
    for m in matchmaking.get_matches(user, db=db, include_unmatched=True):
        target = db.get(User, m.bot_id)
        item = serialize_match(m, target)
        item["is_partner"] = target is not None and target.kind == "real"
        items.append(item)
    return _render(request, "matches.html", matches=items, nav=True)

# ---------------------------------------------------------------------- chat
def _chat_items(match: Match, db: DBSession) -> list[dict]:
    """Bot-channel messages and Moments already due, oldest first (same filter as the history endpoint)."""
    rows = db.exec(
        select(Message)
        .where(
            Message.match_id == match.id,
            Message.channel.in_([bot_chat.BOT_CHANNEL, bot_chat.EVENT_CHANNEL]),
            Message.created_at <= datetime.now(timezone.utc),
        )
        .order_by(Message.created_at, Message.id)
    ).all()
    items, ghosted_seen = [], False
    for m in rows:
        if m.channel == bot_chat.EVENT_CHANNEL:
            kind = "event"
            ghosted_seen = ghosted_seen or m.moment_type == bot_chat.MOMENT_GHOSTED
        else:
            kind = "bot" if m.sender_id == match.bot_id else "user"
        items.append({
            "id": m.id, "from": kind, "text": m.text, "moment_type": m.moment_type,
            "created_at": m.created_at.isoformat(),
            "status": "read" if kind == "user" and ghosted_seen else None,
        })
    return items


@router.get("/chat/{match_id}", response_class=HTMLResponse)
def chat_page(
    match_id: int, request: Request, user: User = Depends(page_user), db: DBSession = Depends(get_db)
):
    from app.services import couple as couple_service

    match = db.get(Match, match_id)
    if match is None or match.status not in ("matched", "unmatched"):
        raise HTTPException(status_code=404, detail="Chat not found.")
    if match.user_id != user.id:
        raise HTTPException(status_code=403, detail="That chat does not belong to you.")
    target = db.get(User, match.bot_id)
    if couple_service.partner_target(db, match) is not None:
        items = [
            couple_service.serialize_couple_message(m, user.id)
            for m in couple_service.couple_rows(db, match)
        ]
        return _render(
            request, "chat.html", match=serialize_match(match, target), bot=serialize_bot(target),
            items=items, ghosted=False, closed=False, is_partner=True, nav=True,
        )
    bot = target
    items = _chat_items(match, db)
    # Closed once the "unmatched" Moment is due, so the form does not vanish before the last message.
    closed = any(i["moment_type"] == bot_chat.MOMENT_UNMATCHED for i in items)
    return _render(
        request, "chat.html", match=serialize_match(match, bot), bot=serialize_bot(bot),
        items=items, ghosted=bool(match.ghosted), closed=closed, is_partner=False, nav=True,
    )
