"""Persona seeder (owned by Dev B).

Validates data/personas.json with the shared PersonaBank schema and upserts the
personas as bot User rows keyed by persona_id, in a single transaction.
"""
import json
import logging
from pathlib import Path
from typing import Optional

from pydantic import ValidationError
from sqlalchemy.engine import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import User, get_engine
from app.persona_schema import Persona, PersonaBank

logger = logging.getLogger(__name__)


class PersonaSeedError(RuntimeError):
    """Raised when the persona file is missing or contains an invalid persona."""


def _format_errors(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'persona'}: {e['msg']}" for e in exc.errors()
    )


def load_personas(path: Path) -> list[Persona]:
    """Read and validate the persona file; raise PersonaSeedError naming the file/persona."""
    path = Path(path)
    if not path.is_file():
        raise PersonaSeedError(f"Persona file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PersonaSeedError(f"Persona file {path} could not be read as JSON: {exc}") from exc
    items = raw.get("personas") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise PersonaSeedError(f"Persona file {path} must be an object with a 'personas' list")

    personas: list[Persona] = []
    for index, item in enumerate(items):
        label = item.get("persona_id") if isinstance(item, dict) else None
        label = label or f"#{index}"
        try:
            personas.append(Persona.model_validate(item))
        except ValidationError as exc:
            raise PersonaSeedError(
                f"Invalid persona '{label}' in {path}: {_format_errors(exc)}"
            ) from exc
    try:
        PersonaBank(personas=personas)  # cross-persona checks (unique persona_id)
    except ValidationError as exc:
        raise PersonaSeedError(f"Invalid persona file {path}: {_format_errors(exc)}") from exc
    return personas


def _apply(row: User, p: Persona) -> None:
    row.kind = "bot"
    row.session_id = None
    row.role = None
    row.display_name = p.display_name
    row.age = p.age
    row.gender = p.gender
    row.looking_for = p.looking_for
    row.bio = p.bio
    row.interests = list(p.interests)
    row.avatar = p.avatar
    row.personality = p.personality
    row.speaking_style = p.speaking_style
    row.archetype = p.archetype.value
    row.likes_back = p.likes_back
    directive = p.agentic_directive.model_dump()
    directive["archetype"] = p.archetype.value
    row.agentic_directive = directive
    row.script_bank = p.script_bank.model_dump()


def seed_personas(path: Path, engine: Optional[Engine] = None) -> int:
    """Idempotently load personas from `path` into the User table. Returns persona count."""
    personas = load_personas(path)  # validate everything before touching the DB
    engine = engine or get_engine()
    with DBSession(engine) as db:
        with db.begin():
            existing = {
                u.persona_id: u
                for u in db.exec(select(User).where(User.persona_id.is_not(None))).all()
            }
            for p in personas:
                row = existing.get(p.persona_id)
                if row is None:
                    row = User(persona_id=p.persona_id, display_name=p.display_name,
                               age=p.age, gender=p.gender, looking_for=p.looking_for)
                _apply(row, p)
                db.add(row)
    logger.info("Seeded %d personas from %s", len(personas), path)
    return len(personas)
