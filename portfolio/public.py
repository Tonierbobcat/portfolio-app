from flask import Blueprint, render_template

from .db import connect, read_state
from .likes import engagement
from .photos import photo_aspect

public = Blueprint("public", __name__)

@public.get("/")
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
                           content=state["content"], home=home, engagement=counts)
