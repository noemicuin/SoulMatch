import copy
import json
from pathlib import Path

import pytest
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import User
from app.services.seeder import PersonaSeedError, seed_personas

REAL = Path(__file__).resolve().parent.parent / "data" / "personas.json"


def _write(tmp_path, data):
    p = tmp_path / "personas.json"
    p.write_text(json.dumps(data))
    return p


def _real():
    return json.loads(REAL.read_text(encoding="utf-8"))


def _bots(engine):
    with DBSession(engine) as db:
        return db.exec(select(User)).all()


def test_seed_real_file_idempotent(engine):
    n = seed_personas(REAL, engine)
    first = {u.persona_id: u.id for u in _bots(engine)}
    seed_personas(REAL, engine)
    seed_personas(REAL, engine)
    rows = _bots(engine)
    assert len(rows) == n == len(first)
    assert {u.persona_id: u.id for u in rows} == first
    for u in rows:
        assert u.kind == "bot" and u.session_id is None
        assert u.archetype in ("Catfish", "Ghoster", "Dry_Texter")
        assert u.agentic_directive["archetype"] == u.archetype
        assert u.script_bank["opener"]


def test_upsert_updates_existing(engine, tmp_path):
    data = _real()
    data["personas"] = data["personas"][:1]
    seed_personas(_write(tmp_path, data), engine)
    data["personas"][0]["bio"] = "changed bio"
    seed_personas(_write(tmp_path, data), engine)
    rows = _bots(engine)
    assert len(rows) == 1 and rows[0].bio == "changed bio"


def test_missing_file(engine, tmp_path):
    with pytest.raises(PersonaSeedError, match="nope.json"):
        seed_personas(tmp_path / "nope.json", engine)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(age=17),
        lambda p: p["script_bank"].update(opener=[]),
        lambda p: p["script_bank"].update(opener=["   "]),
        lambda p: p["script_bank"].update(opener=["x" * 501]),
    ],
)
def test_invalid_persona_rejected_and_named(engine, tmp_path, mutate):
    data = copy.deepcopy(_real())
    target = data["personas"][3]
    mutate(target)
    with pytest.raises(PersonaSeedError, match=target["persona_id"]):
        seed_personas(_write(tmp_path, data), engine)
    assert _bots(engine) == []  # nothing seeded
