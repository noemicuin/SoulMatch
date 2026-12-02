"""Bot photos: listed from the avatar's folder, shown on cards, and never reveal the archetype."""

import json
from pathlib import Path

from app import serializers
from app.models import User
from app.persona_schema import PersonaBank

ROOT = Path(__file__).resolve().parent.parent


def _bank():
    return PersonaBank.model_validate(json.loads((ROOT / "data" / "personas.json").read_text(encoding="utf-8")))


def test_list_photos_orders_numerically_and_ignores_non_paths(tmp_path, monkeypatch):
    folder = tmp_path / "avatars" / "ann"
    folder.mkdir(parents=True)
    for name in ("10.jpg", "2.jpg", "1.jpg", "notes.txt"):
        (folder / name).write_bytes(b"x")
    monkeypatch.setattr(serializers, "STATIC_DIR", tmp_path)
    assert serializers.list_photos("avatars/ann/1.jpg") == [
        "avatars/ann/1.jpg",
        "avatars/ann/2.jpg",
        "avatars/ann/10.jpg",
    ]
    assert serializers.list_photos("🙂") == [] and serializers.list_photos(None) == []
    assert serializers.list_photos("avatars/missing/1.jpg") == []


def test_every_persona_avatar_file_exists_and_path_hides_the_archetype():
    for p in _bank().personas:
        if not p.avatar:
            continue
        assert (ROOT / "app" / "static" / p.avatar).is_file(), p.persona_id
        lowered = p.avatar.lower()
        assert p.persona_id not in lowered
        assert not any(word in lowered for word in ("catfish", "ghoster", "dry", "texter"))
        assert p.display_name.lower() in lowered


def test_serialize_bot_includes_photos(monkeypatch, tmp_path):
    folder = tmp_path / "avatars" / "bo"
    folder.mkdir(parents=True)
    (folder / "1.jpg").write_bytes(b"x")
    monkeypatch.setattr(serializers, "STATIC_DIR", tmp_path)
    bot = User(
        id=1,
        kind="bot",
        display_name="Bo",
        age=30,
        gender="male",
        looking_for="female",
        avatar="avatars/bo/1.jpg",
    )
    assert serializers.serialize_bot(bot)["photos"] == ["avatars/bo/1.jpg"]


def _photo_world(tmp_path, monkeypatch, engine, count):
    """A bot with ``count`` photos in a temp static folder, and a signed-in client."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlmodel import Session as DBSession

    from app.routers import pages
    from app.services import matchmaking
    from app.services.auth import get_db
    from tests.test_pages import FORM

    folder = tmp_path / "avatars" / "ivy"
    folder.mkdir(parents=True)
    for i in range(1, count + 1):
        (folder / f"{i}.jpg").write_bytes(b"x")
    monkeypatch.setattr(serializers, "STATIC_DIR", tmp_path)
    monkeypatch.setattr(matchmaking.bot_chat, "on_match", lambda match, **kw: None)
    app = FastAPI()
    app.include_router(pages.router)

    def _db():
        with DBSession(engine) as s:
            yield s

    app.dependency_overrides[get_db] = _db
    client = TestClient(app, follow_redirects=False)
    client.post("/onboarding", data=FORM)
    with DBSession(engine) as s:
        s.add(
            User(
                kind="bot",
                display_name="Ivy",
                age=28,
                gender="female",
                looking_for="male",
                bio="hi",
                interests=[],
                likes_back=True,
                persona_id="ivy",
                archetype="Catfish",
                avatar="avatars/ivy/1.jpg",
            )
        )
        s.commit()
        bot_id = s.query(User).filter(User.display_name == "Ivy").one().id
    return client, bot_id


def test_card_match_screen_and_chat_show_every_photo(tmp_path, monkeypatch, engine):
    client, bot_id = _photo_world(tmp_path, monkeypatch, engine, count=4)
    card = client.get("/browse").text
    assert card.count('<img class="card-photo') == 4 and "photo-nav next" in card
    match_screen = client.post("/browse/swipe", data={"bot_id": bot_id, "direction": "like"}).text
    assert match_screen.count('<img class="card-photo') == 4
    match_id = int(match_screen.split("/chat/")[1].split('"')[0])
    chat = client.get(f"/chat/{match_id}").text
    assert chat.count('<img class="card-photo') == 4 and "View Ivy's photos (4)" in chat
    assert "/static/js/photos.js" in chat


def test_single_photo_has_no_arrows(tmp_path, monkeypatch, engine):
    client, _ = _photo_world(tmp_path, monkeypatch, engine, count=1)
    card = client.get("/browse").text
    assert card.count('<img class="card-photo') == 1 and "photo-nav" not in card


def test_every_persona_has_one_caption_per_photo():
    for p in _bank().personas:
        if not p.avatar:
            continue
        folder = ROOT / "app" / "static" / Path(p.avatar).parent
        assert len(p.agentic_directive.photo_captions) == len(list(folder.glob("*.jpg"))), p.persona_id


def test_captions_reach_the_prompt_but_not_the_browser():
    from app.agents.characters import build_character
    from app.agents.prompts import build_instructions

    bot = User(
        kind="bot",
        display_name="Marcus",
        age=29,
        gender="male",
        looking_for="female",
        bio="b",
        personality="p",
        speaking_style="s",
        archetype="Ghoster",
        avatar=None,
        agentic_directive={"photo_captions": ["on a lake dock holding a large fish"]},
    )
    text = build_instructions(build_character(bot))
    assert "1. on a lake dock holding a large fish" in text and "Your profile photos" in text
    assert "photo_captions" not in serializers.serialize_bot(
        bot
    ) and "agentic_directive" not in serializers.serialize_bot(bot)
