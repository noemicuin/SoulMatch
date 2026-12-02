"""Profile service (owned by Dev A).

Profile fields are columns on the User row. Age is a display field only and is
never used to select bots. `validate_profile` is reusable (e.g. by the session
service) so create/join/update share one set of rules.
"""
from typing import Any, Optional

from sqlmodel import Session as DBSession

from app.models import User

MIN_AGE = 18
GENDERS = ("male", "female")
# "everyone" is interested in both (bi).
EVERYONE = "everyone"
LOOKING_FOR = (*GENDERS, EVERYONE)
REQUIRED_FIELDS = ("display_name", "age", "gender", "looking_for")
PROFILE_FIELDS = ("display_name", "age", "gender", "looking_for", "bio", "interests", "avatar")
MAX_NAME = 50
MAX_BIO = 500
MAX_INTERESTS = 20
MAX_INTEREST_LEN = 40


class ProfileValidationError(ValueError):
    """Raised with a user-facing message when a submitted profile is invalid."""


def validate_profile(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    """Return a cleaned dict of profile fields, or raise ProfileValidationError.

    With partial=True (updates), only the supplied fields are checked and returned.
    Unknown keys are ignored.
    """
    if not isinstance(data, dict):
        raise ProfileValidationError("Profile must be an object.")
    if not partial:
        for field in REQUIRED_FIELDS:
            if data.get(field) in (None, ""):
                raise ProfileValidationError(f"{field} is required.")

    clean: dict[str, Any] = {}
    if "display_name" in data:
        name = data["display_name"]
        if not isinstance(name, str) or not name.strip():
            raise ProfileValidationError("display_name is required.")
        name = name.strip()
        if len(name) > MAX_NAME:
            raise ProfileValidationError(f"display_name must be at most {MAX_NAME} characters.")
        clean["display_name"] = name

    if "age" in data:
        age = data["age"]
        if isinstance(age, str) and age.strip().lstrip("-").isdigit():
            age = int(age.strip())
        if isinstance(age, bool) or not isinstance(age, int):
            raise ProfileValidationError("age must be a whole number.")
        if age < MIN_AGE:
            raise ProfileValidationError(f"You must be {MIN_AGE} or older.")
        if age > 120:
            raise ProfileValidationError("age is not valid.")
        clean["age"] = age

    for field, allowed, message in (
        ("gender", GENDERS, "gender must be 'male' or 'female'."),
        ("looking_for", LOOKING_FOR, "looking_for must be 'male', 'female' or 'everyone'."),
    ):
        if field in data:
            value = data[field]
            value = value.strip().lower() if isinstance(value, str) else value
            if value not in allowed:
                raise ProfileValidationError(message)
            clean[field] = value

    if "bio" in data:
        bio = data["bio"] if data["bio"] is not None else ""
        if not isinstance(bio, str):
            raise ProfileValidationError("bio must be text.")
        bio = bio.strip()
        if len(bio) > MAX_BIO:
            raise ProfileValidationError(f"bio must be at most {MAX_BIO} characters.")
        clean["bio"] = bio

    if "interests" in data:
        interests = data["interests"] if data["interests"] is not None else []
        if not isinstance(interests, (list, tuple)) or not all(isinstance(i, str) for i in interests):
            raise ProfileValidationError("interests must be a list of text values.")
        items = [i.strip() for i in interests if i.strip()]
        if len(items) > MAX_INTERESTS or any(len(i) > MAX_INTEREST_LEN for i in items):
            raise ProfileValidationError("interests list is too long.")
        clean["interests"] = items

    if "avatar" in data:
        avatar = data["avatar"]
        if avatar is not None and not isinstance(avatar, str):
            raise ProfileValidationError("avatar must be text.")
        avatar = avatar.strip() or None if isinstance(avatar, str) else None
        # Photo paths are set by the server after an upload, never from user input.
        if avatar is not None and ("/" in avatar or "\\" in avatar or len(avatar) > 16):
            raise ProfileValidationError("avatar must be a short text or emoji. Upload a photo instead.")
        clean["avatar"] = avatar

    return clean


def create_profile(
    db: DBSession,
    data: dict[str, Any],
    session_id: Optional[int] = None,
    role: Optional[str] = None,
) -> User:
    """Validate and store a new real-user profile as a User row."""
    clean = validate_profile(data)
    user = User(kind="real", session_id=session_id, role=role, **clean)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_profile(user: User) -> User:
    """Return the stored profile (the user's own row)."""
    return user


def update_profile(user: User, changes: dict, db: Optional[DBSession] = None) -> User:
    """Validate and apply changes to the profile. Persists when `db` is given."""
    clean = validate_profile(changes, partial=True)
    for key, value in clean.items():
        setattr(user, key, value)
    if db is not None:
        db.add(user)
        db.commit()
        db.refresh(user)
    return user
