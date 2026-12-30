import os
import secrets
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
UPLOADS = DATA / "photos"
PREVIEWS = DATA / "previews"
DATABASE_URL = os.getenv("DATABASE_URL", "")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "password")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
ADMIN_SESSION_SECONDS = 3600
UPLOAD_LIMIT_CAP_MB = 40  # Leave room for base64 encoding and metadata in the 64 MiB request limit.

def configure(app):
    try:
        upload_limit = int(os.getenv("MAX_UPLOAD_MB", "8"))
    except ValueError as exc:
        raise ValueError("MAX_UPLOAD_MB must be a whole number between 1 and 40.") from exc
    if not 1 <= upload_limit <= UPLOAD_LIMIT_CAP_MB:
        raise ValueError(f"MAX_UPLOAD_MB must be between 1 and {UPLOAD_LIMIT_CAP_MB}.")
    DATA.mkdir(parents=True, exist_ok=True)
    UPLOADS.mkdir(exist_ok=True)
    PREVIEWS.mkdir(exist_ok=True)
    key_file = DATA / "session.key"
    try:
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or key_file.read_text().strip(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=COOKIE_SECURE,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=ADMIN_SESSION_SECONDS,
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,
        MAX_UPLOAD_MB=upload_limit,
        WTF_CSRF_TIME_LIMIT=ADMIN_SESSION_SECONDS,
    )
    Image.MAX_IMAGE_PIXELS = 30_000_000
