import secrets
from flask import Blueprint, abort, jsonify, request, session

from .db import connect, execute, read_state

likes = Blueprint("likes", __name__)

def visitor():
    if "visitor" not in session:
        session["visitor"] = secrets.token_urlsafe(24)
    return session["visitor"]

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

@likes.post("/api/likes/<photo_id>")
def like(photo_id):
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or type(body.get("liked")) is not bool:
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
