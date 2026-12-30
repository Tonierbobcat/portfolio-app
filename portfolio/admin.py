import json
import re

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from .content import checked_text, instagram_profile
from .config import MAX_UPLOAD_MB
from .db import connect, execute, read_state
from .likes import with_counts
from .photos import upload_image

admin = Blueprint("admin", __name__)

@admin.get("/admin")
def dashboard():
    with connect() as db:
        state = read_state(db)
        if not current_user.is_authenticated:
            return render_template("login.html", content=state["content"], error="")
        state = with_counts(db, state)
    return render_template("admin.html", state=state, max_upload_cap=MAX_UPLOAD_MB)

@admin.put("/api/admin/state")
@login_required
def update_state():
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
            limit = settings["max_upload_mb"]
            if type(limit) is not int or not 1 <= limit <= MAX_UPLOAD_MB:
                raise ValueError(f"Upload limit must be a whole number between 1 and {MAX_UPLOAD_MB} MB.")
            content["max_upload_mb"] = limit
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
                    source = upload_image(source, content["max_upload_mb"])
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
