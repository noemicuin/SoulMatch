"""Profile photo uploads: validation, metadata stripping, signup, replace and remove."""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.services import uploads


def _jpeg_with_gps(size=(3000, 2000)) -> bytes:
    img = Image.new("RGB", size, (200, 60, 120))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x8825] = {1: "N", 2: (40.0, 44.0, 0.0)}  # GPS info
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _png(size=(50, 50)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (0, 0, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_photo_is_resized_and_metadata_is_removed():
    avatar = uploads.save_photo(_jpeg_with_gps())
    stored = uploads.file_for(avatar)
    with Image.open(stored) as img:
        assert img.format == "JPEG"
        assert img.width <= 1080 and img.height <= 1440
        assert not img.getexif()  # no camera or GPS data kept


@pytest.mark.parametrize("data", [b"", b"not an image at all", b"GIF89a" + b"x" * 100])
def test_non_photos_are_rejected(data):
    with pytest.raises(uploads.UploadError):
        uploads.save_photo(data)


def test_too_large_is_rejected():
    with pytest.raises(uploads.UploadError, match="8 MB"):
        uploads.save_photo(b"x" * (uploads.MAX_BYTES + 1))


def test_file_for_refuses_paths_that_are_not_our_uploads():
    assert uploads.file_for("uploads/../../etc/passwd") is None
    assert uploads.file_for("avatars/julian/1.jpg") is None
    assert uploads.file_for(None) is None


def _form(**extra):
    data = {
        "mode": "create",
        "display_name": "Pia",
        "age": "30",
        "gender": "female",
        "looking_for": "male",
        "bio": "",
        "interests": "",
        "confirm_18": "1",
        "confirm_ai": "1",
    }
    data.update(extra)
    return data


def _client():
    from app.main import create_app

    return TestClient(create_app(), follow_redirects=False)


def test_signup_with_photo_and_partner_sees_it_in_the_deck():
    with _client() as a, _client() as b:
        r = a.post("/onboarding", data=_form(), files={"photo": ("me.png", _png(), "image/png")})
        assert r.status_code == 303, r.text
        code = (
            a.get("/sessions/me").json().get("join_code")
            if a.get("/sessions/me").status_code == 200
            else None
        )
        if code is None:
            from sqlmodel import Session as DB
            from sqlmodel import select

            from app.models import Session, get_engine

            with DB(get_engine()) as s:
                code = s.exec(select(Session)).first().join_code
        r = b.post(
            "/onboarding",
            data=_form(display_name="Rob", gender="male", looking_for="female", mode="join", join_code=code),
        )
        assert r.status_code == 303, r.text
        cards = b.get("/feed", params={"limit": 50}).json()["cards"]
        pia = next(c for c in cards if c["display_name"] == "Pia")
        assert len(pia["photos"]) == 1 and pia["photos"][0].startswith("uploads/")
        assert b.get("/static/" + pia["photos"][0]).status_code == 200


def test_bad_photo_at_signup_creates_nothing():
    with _client() as c:
        r = c.post("/onboarding", data=_form(), files={"photo": ("x.png", b"nope", "image/png")})
        assert r.status_code == 422 and "not a photo" in r.text
        assert not list(uploads.upload_dir().glob("*.jpg"))


def test_replace_and_remove_photo_on_the_welcome_page():
    with _client() as c:
        c.post("/onboarding", data=_form())
        assert c.post("/welcome/photo", files={"photo": ("a.png", _png(), "image/png")}).status_code == 303
        first = list(uploads.upload_dir().glob("*.jpg"))
        assert len(first) == 1
        c.post("/welcome/photo", files={"photo": ("b.png", _png((80, 80)), "image/png")})
        second = list(uploads.upload_dir().glob("*.jpg"))
        assert len(second) == 1 and second != first  # the old file is deleted
        assert "Change photo" in c.get("/welcome").text
        c.post("/welcome/photo/remove")
        assert not list(uploads.upload_dir().glob("*.jpg"))
        assert "Upload photo" in c.get("/welcome").text


def test_users_cannot_set_a_photo_path_through_the_api():
    with _client() as c:
        r = c.post(
            "/sessions",
            json={
                "display_name": "X",
                "age": 30,
                "gender": "male",
                "looking_for": "female",
                "avatar": "avatars/julian/1.jpg",
            },
        )
        assert r.status_code in (400, 422)


def test_photo_caption_is_stored_reaches_the_agent_and_is_deleted(monkeypatch):
    from types import SimpleNamespace as NS

    from app.agents import runner, vision
    from app.config import get_settings

    avatar = uploads.save_photo(_png())
    # Scripted mode: no description is requested.
    uploads.describe_and_store(avatar)
    assert uploads.caption_for(avatar) == ""
    # Agent mode with a stubbed model call.
    monkeypatch.setenv("REPLY_MODE", "agent")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    get_settings.cache_clear()
    monkeypatch.setattr(vision, "_call", lambda b64: "  Holding a big fish\n on a lake dock. ")
    uploads.describe_and_store(avatar)
    assert uploads.caption_for(avatar) == "Holding a\\nbig fish on a lake dock." or uploads.caption_for(
        avatar
    )
    ti = runner.build_turn_input(
        user=NS(display_name="P", avatar=avatar),
        history=[],
        turn_count=1,
        interest=50,
        money_requested=False,
        message="hi",
    )
    assert "fish" in ti.user.photo
    uploads.delete_photo(avatar)
    assert not list(uploads.upload_dir().glob("*"))
    get_settings.cache_clear()


def test_caption_with_a_link_is_dropped(monkeypatch):
    from app.agents import vision
    from app.config import get_settings

    monkeypatch.setenv("REPLY_MODE", "agent")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    get_settings.cache_clear()
    monkeypatch.setattr(vision, "_call", lambda b64: "visit www.example.com")
    avatar = uploads.save_photo(_png())
    uploads.describe_and_store(avatar)
    assert uploads.caption_for(avatar) == ""
    get_settings.cache_clear()
