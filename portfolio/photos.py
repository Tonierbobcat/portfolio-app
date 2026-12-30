import base64
import hashlib
import io
import os
import re
import secrets
from pathlib import Path

from flask import Blueprint, abort, request, send_from_directory
from flask_login import current_user
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import ROOT, UPLOADS, PREVIEWS
from .db import connect, read_state

media = Blueprint("media", __name__)

PHOTO_PATHS = ("/static/photos/", "/media/", "/photo-preview/", "/photo-display/")


@media.before_app_request
def discourage_direct_photo_navigation():
    # Browsers mark a direct navigation differently from an inline image load.
    if request.path.startswith(PHOTO_PATHS) and request.headers.get("Sec-Fetch-Dest") in {"document", "frame", "iframe"}:
        if not current_user.is_authenticated:
            abort(403)


@media.after_app_request
def photo_response_headers(response):
    if request.path.startswith(PHOTO_PATHS):
        response.vary.add("Sec-Fetch-Dest")
        response.vary.add("Cookie")
        if response.status_code >= 400:
            response.headers["Cache-Control"] = "no-store"
    return response


def photo_source(source):
    if source.startswith("/static/photos/"):
        return ROOT / "static" / "photos" / Path(source).name
    if source.startswith("/media/"):
        return UPLOADS / Path(source).name
    return None


def visible_photo(photo_id):
    with connect() as db:
        state = read_state(db)
    photo = next((p for p in state["photos"] if p["id"] == photo_id), None)
    if photo is None or (photo["status"] != "Published" and not current_user.is_authenticated):
        abort(404)
    return photo


@media.get("/photo-display/<photo_id>")
def display_photo(photo_id):
    photo = visible_photo(photo_id)
    original = photo_source(photo["src"])
    if original is None or not original.is_file():
        abort(404)
    response = send_from_directory(original.parent, original.name)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def photo_aspect(photo):
    original = photo_source(photo["src"])
    if original is None:
        return 1.5
    try:
        with Image.open(original) as im:
            return round(im.width / im.height, 5)
    except (OSError, ValueError, ZeroDivisionError):
        return 1.5

def upload_image(source, max_upload_mb):
    if not isinstance(source, str) or not re.match(r"^data:image/(jpeg|png|webp);base64,", source):
        raise ValueError("Unsupported image.")
    try:
        encoded = source.split(",", 1)[1]
        limit = max_upload_mb * 1024 * 1024
        if len(encoded) > 4 * ((limit + 2) // 3):
            raise ValueError(f"Image exceeds {max_upload_mb} MB.")
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > limit:
            raise ValueError(f"Image exceeds {max_upload_mb} MB.")
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in {"JPEG", "PNG", "WEBP"} or im.width * im.height > 30_000_000:
                raise ValueError("Unsupported or oversized image.")
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((2400, 2400))
            name = secrets.token_hex(16) + ".jpg"
            im.save(UPLOADS / name, "JPEG", quality=88, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid image.") from exc
    return "/media/" + name

@media.get("/photo-preview/<photo_id>/<int:width>")
def photo_preview(photo_id, width):
    if width not in (480, 960):
        abort(404)
    photo = visible_photo(photo_id)
    source = photo["src"]
    original = photo_source(source)
    if original is None or not original.is_file():
        abort(404)
    key = hashlib.sha256((source + str(original.stat().st_mtime_ns) + str(width)).encode()).hexdigest()
    destination = PREVIEWS / (key + ".webp")
    if not destination.exists():
        temporary = PREVIEWS / (secrets.token_hex(16) + ".tmp")
        try:
            with Image.open(original) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((width, width * 2), Image.Resampling.LANCZOS)
                im.save(temporary, "WEBP", quality=82, method=4)
            os.replace(temporary, destination)
        except (OSError, ValueError, Image.DecompressionBombError):
            abort(404)
        finally:
            temporary.unlink(missing_ok=True)
    response = send_from_directory(PREVIEWS, destination.name, mimetype="image/webp", conditional=True)
    response.headers["Cache-Control"] = "private, max-age=0, must-revalidate" if photo["status"] == "Published" else "private, no-store"
    return response

@media.get("/media/<name>")
def original_media(name):
    if not re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
        abort(404)
    with connect() as db:
        state = read_state(db)
    if not any(p["src"] == "/media/" + name and (p["status"] == "Published" or current_user.is_authenticated) for p in state["photos"]):
        abort(404)
    response = send_from_directory(UPLOADS, name)
    response.headers["Cache-Control"] = "private, no-store"
    return response
