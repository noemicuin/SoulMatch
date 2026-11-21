"""Session service (owned by Dev A)."""
from app.models import Session, User


def create_session(profile: dict) -> tuple[Session, User]:
    raise NotImplementedError


def join_session(join_code: str, profile: dict) -> tuple[Session, User]:
    raise NotImplementedError
