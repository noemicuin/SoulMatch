"""Profile service (owned by Dev A)."""
from app.models import User


def get_profile(user: User) -> User:
    raise NotImplementedError


def update_profile(user: User, changes: dict) -> User:
    raise NotImplementedError
