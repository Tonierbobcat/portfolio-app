import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, session
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
DATA.mkdir(parents=True, exist_ok=True)
UPLOADS = DATA / "photos"
UPLOADS.mkdir(exist_ok=True)
PREVIEWS = DATA / "previews"
PREVIEWS.mkdir(exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", "")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "password")
PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
KEY_FILE = DATA / "session.key"
try:
    with KEY_FILE.open("x") as f:
        f.write(secrets.token_hex(32))
    KEY_FILE.chmod(0o600)
except FileExistsError:
    pass
app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or KEY_FILE.read_text().strip(),
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=COOKIE_SECURE,
                  SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=3600,
                  MAX_CONTENT_LENGTH=64 * 1024 * 1024)
Image.MAX_IMAGE_PIXELS = 30_000_000
AUTH_VERSION = hmac.new(app.secret_key.encode(), (ADMIN_USERNAME + "\0" + ADMIN_PASSWORD).encode(), hashlib.sha256).hexdigest()

def connect():
    if DATABASE_URL:
        import psycopg
        return psycopg.connect(DATABASE_URL)
    db = sqlite3.connect(DATA / "portfolio.db", timeout=15)
    db.execute("PRAGMA journal_mode=WAL")
    return db

def execute(db, query, values=()):
    return db.execute(query.replace("?", "%s") if DATABASE_URL else query, values)

def initialize():
    with connect() as db:
        execute(db, "CREATE TABLE IF NOT EXISTS portfolio (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        execute(db, "CREATE TABLE IF NOT EXISTS likes (photo TEXT NOT NULL, visitor TEXT NOT NULL, PRIMARY KEY(photo, visitor))")
        execute(db, "CREATE TABLE IF NOT EXISTS login_attempts (address TEXT NOT NULL, ts BIGINT NOT NULL)")
        execute(db, "INSERT INTO portfolio(id,payload) VALUES(1,?) ON CONFLICT(id) DO NOTHING",
                ((ROOT / "seed.json").read_text(),))

DEFAULT_CONTENT = json.loads((ROOT / "seed.json").read_text())["content"]
OLD_HEADLINE = "Photographs and Films from Places in Between"
OLD_INTRO = "A personal body of work in photography and short film — quiet observations from Japan, Austria, and elsewhere."

def instagram_profile(value):
    value = checked_text(value, 500)
    if not value:
        return ""
    if value.startswith("@"):
        username = value[1:]
    elif re.fullmatch(r"[A-Za-z0-9._]{1,30}", value):
        username = value
    else:
        candidate = value if "://" in value else "https://" + value
        parsed = urlsplit(candidate)
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"instagram.com", "www.instagram.com"}:
            raise ValueError("Enter an Instagram profile URL or username.")
        username = parsed.path.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username):
        raise ValueError("Enter an Instagram profile URL or username.")
    return "https://www.instagram.com/" + username + "/"

def normalize_content(content):
    result = {**DEFAULT_CONTENT, **content}
    if "films_enabled" not in content:
        if content.get("headline") == OLD_HEADLINE:
            result["headline"] = DEFAULT_CONTENT["headline"]
        if content.get("intro") == OLD_INTRO:
            result["intro"] = DEFAULT_CONTENT["intro"]
    return result

def read_state(db, lock=False):
    suffix = " FOR UPDATE" if lock and DATABASE_URL else ""
    if lock and not DATABASE_URL:
        execute(db, "BEGIN IMMEDIATE")
    row = execute(db, "SELECT payload FROM portfolio WHERE id=1" + suffix).fetchone()
    state = json.loads(row[0])
    state["content"] = normalize_content(state.get("content", {}))
    return state

def csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]

def visitor():
    if "visitor" not in session:
        session["visitor"] = secrets.token_urlsafe(24)
    return session["visitor"]

def authorized():
    return hmac.compare_digest(str(session.get("admin", "")), AUTH_VERSION)

def require_admin():
    if not authorized():
        abort(401)

def verify_csrf():
    token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
    if not session.get("csrf") or not hmac.compare_digest(token, session["csrf"]):
        abort(403)

def engagement(db, photos):
    identity = visitor()
    rows = execute(db, "SELECT photo,COUNT(*),MAX(CASE WHEN visitor=? THEN 1 ELSE 0 END) FROM likes GROUP BY photo", (identity,)).fetchall()
    counts = {row[0]: {"count": int(row[1]), "liked": bool(row[2])} for row in rows}
    return {p["id"]: counts.get(p["id"], {"count": 0, "liked": False}) for p in photos}

def with_counts(db, state):
    counts = engagement(db, state["photos"])
    for p in state["photos"]:
        p["likes"] = counts[p["id"]]["count"]
    return state

@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.path.startswith(("/admin", "/api", "/logout")) or request.path == "/":
        response.headers["Cache-Control"] = "no-store"
    return response

def photo_aspect(photo):
    source = photo["src"]
    if source.startswith("/static/photos/"):
        original = ROOT / "static" / "photos" / Path(source).name
    elif source.startswith("/media/"):
        original = UPLOADS / Path(source).name
    else:
        return 1.5
    try:
        with Image.open(original) as im:
            return round(im.width / im.height, 5)
    except (OSError, ValueError, ZeroDivisionError):
        return 1.5

@app.get("/")
def index():
    with connect() as db:
        state = read_state(db)
        photos = [dict(p, aspect=photo_aspect(p)) for p in state["photos"] if p["status"] == "Published"]
        counts = engagement(db, photos)
    slots = ["street", "fog", "train", "shadow", "gion", "alps"]
    home = {slot: p for slot in slots for p in photos if p["id"] == slot}
    used = set(p["id"] for p in home.values())
    remaining = iter(p for p in photos if p["id"] not in used)
    for slot in slots:
        if slot not in home:
            photo = next(remaining, None)
            if photo:
                home[slot] = photo
    return render_template("index.html", photos=photos, categories=state["categories"],
                           content=state["content"], home=home, engagement=counts, csrf=csrf())

@app.route("/admin", methods=["GET", "POST"])
def admin():
    with connect() as db:
        brand = read_state(db)["content"]
    if request.method == "POST":
        verify_csrf()
        address = hashlib.sha256((request.remote_addr or "unknown").encode()).hexdigest()
        now = int(time.time())
        with connect() as db:
            execute(db, "DELETE FROM login_attempts WHERE ts<?", (now - 900,))
            count = execute(db, "SELECT COUNT(*) FROM login_attempts WHERE address=?", (address,)).fetchone()[0]
            if count >= 10:
                return render_template("login.html", content=brand, csrf=csrf(), error="Too many attempts. Try again in 15 minutes."), 429
            valid_password = check_password_hash(PASSWORD_HASH, request.form.get("password", "")[:1024])
            valid_username = hmac.compare_digest(request.form.get("username", ""), ADMIN_USERNAME)
            if not (valid_password and valid_username):
                execute(db, "INSERT INTO login_attempts(address,ts) VALUES(?,?)", (address, now))
                return render_template("login.html", content=brand, csrf=csrf(), error="Invalid username or password."), 401
            execute(db, "DELETE FROM login_attempts WHERE address=?", (address,))
        identity = visitor()
        session.clear()
        session["visitor"] = identity
        session["admin"] = AUTH_VERSION
        session.permanent = True
        csrf()
        return redirect("/admin")
    if not authorized():
        return render_template("login.html", content=brand, csrf=csrf(), error="")
    with connect() as db:
        state = with_counts(db, read_state(db))
    return render_template("admin.html", state=state, csrf=csrf())

@app.post("/logout")
def logout():
    require_admin()
    verify_csrf()
    session.pop("admin", None)
    session.pop("csrf", None)
    return "", 204

@app.post("/api/likes/<photo_id>")
def like(photo_id):
    verify_csrf()
    body = request.get_json(silent=True) or {}
    if type(body.get("liked")) is not bool:
        abort(400)
    with connect() as db:
        state = read_state(db, lock=True)
        if not any(p["id"] == photo_id and p["status"] == "Published" for p in state["photos"]):
            abort(404)
        identity = visitor()
        if body["liked"]:
            execute(db, "INSERT INTO likes(photo,visitor) VALUES(?,?) ON CONFLICT(photo,visitor) DO NOTHING", (photo_id, identity))
        else:
            execute(db, "DELETE FROM likes WHERE photo=? AND visitor=?", (photo_id, identity))
        count = execute(db, "SELECT COUNT(*) FROM likes WHERE photo=?", (photo_id,)).fetchone()[0]
    return jsonify(count=count, liked=body["liked"])

def checked_text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("Invalid text field.")
    return value.strip()

def upload_image(source):
    if not isinstance(source, str) or not re.match(r"^data:image/(jpeg|png|webp);base64,", source):
        raise ValueError("Unsupported image.")
    try:
        raw = base64.b64decode(source.split(",", 1)[1], validate=True)
        if len(raw) > 5 * 1024 * 1024:
            raise ValueError("Image exceeds 5 MB.")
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

@app.put("/api/admin/state")
def update_state():
    require_admin()
    verify_csrf()
    incoming = request.get_json(silent=True)
    if not isinstance(incoming, dict):
        return jsonify(error="Invalid request."), 400
    try:
        with connect() as db:
            old = read_state(db, lock=True)
            old_photos = {p["id"]: p for p in old["photos"]}
            categories = incoming["categories"]
            if not isinstance(categories, list) or len(categories) > 100:
                raise ValueError("Invalid categories.")
            categories = [checked_text(c, 80) for c in categories]
            if len(set(categories)) != len(categories) or not all(categories):
                raise ValueError("Categories must be unique.")
            settings = {**old["content"], **incoming["content"]}
            content = {key: checked_text(settings[key], limit) for key, limit in
                       (("site_name", 100), ("tagline", 150), ("admin_label", 100),
                        ("sidebar_footer", 200), ("headline", 300), ("intro", 3000),
                        ("email", 254), ("about", 3000), ("gallery_description", 500))}
            if type(settings["films_enabled"]) is not bool:
                raise ValueError("Films visibility must be true or false.")
            content["films_enabled"] = settings["films_enabled"]
            if type(settings["contact_enabled"]) is not bool:
                raise ValueError("Contact visibility must be true or false.")
            content["contact_enabled"] = settings["contact_enabled"]
            if type(settings["experimental_gallery"]) is not bool:
                raise ValueError("Experimental gallery visibility must be true or false.")
            content["experimental_gallery"] = settings["experimental_gallery"]
            content["instagram_url"] = instagram_profile(settings["instagram_url"])
            if not content["site_name"] or not content["headline"] or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", content["email"]):
                raise ValueError("Invalid title or email.")
            entries = incoming["photos"]
            if not isinstance(entries, list) or len(entries) > 500:
                raise ValueError("Invalid photo list.")
            photos, seen = [], set()
            for p in entries:
                pid = checked_text(p["id"], 80)
                if not re.fullmatch(r"[a-zA-Z0-9_-]+", pid) or pid in seen:
                    raise ValueError("Invalid or duplicate photograph ID.")
                seen.add(pid)
                caption = checked_text(p["caption"], 300)
                category = checked_text(p["category"], 80)
                status = p["status"]
                # A removed category leaves its photographs unclassified.
                if category not in categories and category in old["categories"]:
                    category = ""
                if not caption or (category and category not in categories) or status not in ("Draft", "Published"):
                    raise ValueError("Invalid photo metadata.")
                source = p["src"]
                if source.startswith("data:"):
                    source = upload_image(source)
                elif pid not in old_photos or source != old_photos[pid]["src"]:
                    raise ValueError("Unknown photograph source.")
                photos.append(dict(id=pid, caption=caption, category=category, status=status, src=source))
            for removed in set(old_photos) - seen:
                execute(db, "DELETE FROM likes WHERE photo=?", (removed,))
            state = dict(photos=photos, categories=categories, content=content)
            execute(db, "UPDATE portfolio SET payload=? WHERE id=1", (json.dumps(state),))
            result = with_counts(db, state)
        return jsonify(result)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return jsonify(error=str(exc) if isinstance(exc, ValueError) else "Invalid portfolio data."), 400

@app.get("/photo-preview/<photo_id>/<int:width>")
def photo_preview(photo_id, width):
    if width not in (480, 960):
        abort(404)
    with connect() as db:
        state = read_state(db)
    photo = next((p for p in state["photos"] if p["id"] == photo_id), None)
    if photo is None or (photo["status"] != "Published" and not authorized()):
        abort(404)
    source = photo["src"]
    if source.startswith("/static/photos/"):
        original = ROOT / "static" / "photos" / Path(source).name
    elif source.startswith("/media/"):
        original = UPLOADS / Path(source).name
    else:
        abort(404)
    if not original.is_file():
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

@app.get("/media/<name>")
def media(name):
    if not re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
        abort(404)
    with connect() as db:
        state = read_state(db)
    if not any(p["src"] == "/media/" + name and (p["status"] == "Published" or authorized()) for p in state["photos"]):
        abort(404)
    response = send_from_directory(UPLOADS, name)
    response.headers["Cache-Control"] = "private, no-store"
    return response

initialize()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
