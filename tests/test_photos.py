"""Bot photos: listed from the avatar's folder, shown on cards, and never reveal the archetype."""

import json
from pathlib import Path

from app import serializers
from app.models import User
from app.persona_schema import PersonaBank

ROOT = Path(__file__).resolve().parent.parent


def _bank():
    return PersonaBank.model_validate(json.loads((ROOT / "data" / "personas.json").read_text()))


def test_list_photos_orders_numerically_and_ignores_non_paths(tmp_path, monkeypatch):
    folder = tmp_path / "avatars" / "ann"
    folder.mkdir(parents=True)
    for name in ("10.jpg", "2.jpg", "1.jpg", "notes.txt"):
        (folder / name).write_bytes(b"x")
    monkeypatch.setattr(serializers, "STATIC_DIR", tmp_path)
    assert serializers.list_photos("avatars/ann/1.jpg") == [
        "avatars/ann/1.jpg", "avatars/ann/2.jpg", "avatars/ann/10.jpg",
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
    bot = User(id=1, kind="bot", display_name="Bo", age=30, gender="male", looking_for="female",
               avatar="avatars/bo/1.jpg")
    assert serializers.serialize_bot(bot)["photos"] == ["avatars/bo/1.jpg"]
