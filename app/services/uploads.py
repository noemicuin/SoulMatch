"""Profile photos uploaded by real users.

Every upload is decoded and re-encoded by Pillow, so only real images get stored. Photos are
turned upright, resized to at most 1080x1440 and saved as JPEG with no metadata, which drops
any GPS location from a phone photo. Files get random names and live in ``UPLOAD_DIR``
(on the Fly volume in production). They are served at ``/static/uploads/<name>``, behind the
site password like everything else.
"""

import io
import re
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

UPLOAD_PREFIX = "uploads/"
MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse decompression bombs
MAX_SIZE = (1080, 1440)
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
_NAME = re.compile(r"^[0-9a-f]{32}\.jpg$")


class UploadError(ValueError):
    """Rejected upload; carries a user-facing message."""


def upload_dir() -> Path:
    path = Path(get_settings().upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def file_for(avatar: str | None) -> Path | None:
    """The stored file for an ``uploads/<name>.jpg`` avatar, or None if it is not one."""
    if not avatar or not avatar.startswith(UPLOAD_PREFIX):
        return None
    name = avatar[len(UPLOAD_PREFIX) :]
    if not _NAME.match(name):
        return None
    return upload_dir() / name


def save_photo(data: bytes) -> str:
    """Validate and store a photo. Returns the avatar value (``uploads/<name>.jpg``)."""
    if not data:
        raise UploadError("The photo is empty.")
    if len(data) > MAX_BYTES:
        raise UploadError("The photo is too large. The limit is 8 MB.")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise UploadError("Please upload a JPEG, PNG or WEBP photo.")
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            img.thumbnail(MAX_SIZE)
            name = f"{uuid.uuid4().hex}.jpg"
            img.save(upload_dir() / name, format="JPEG", quality=85, optimize=True)
    except UploadError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise UploadError("That file is not a photo we can read. Please try a JPEG, PNG or WEBP.") from None
    return UPLOAD_PREFIX + name


def delete_photo(avatar: str | None) -> None:
    path = file_for(avatar)
    if path is not None and path.is_file():
        path.unlink()
