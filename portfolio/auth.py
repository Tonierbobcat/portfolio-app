import hashlib
import hmac
import secrets
import time

from flask import Blueprint, current_app, redirect, render_template, request, session
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from .config import ADMIN_USERNAME, ADMIN_PASSWORD, ADMIN_SESSION_SECONDS
from .db import connect, execute, read_state
from .likes import visitor

auth = Blueprint("auth", __name__)
login_manager = LoginManager()
PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)


class AdminSession(UserMixin):
    def __init__(self, token):
        self.id = token


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def auth_version():
    return hmac.new(
        current_app.secret_key.encode(),
        (ADMIN_USERNAME + "\0" + ADMIN_PASSWORD).encode(),
        hashlib.sha256,
    ).hexdigest()


@login_manager.user_loader
def load_user(token):
    if not isinstance(token, str) or len(token) != 43:
        return None
    with connect() as db:
        record = execute(
            db, "SELECT auth_version, expires FROM admin_sessions WHERE token_hash=?",
            (token_hash(token),),
        ).fetchone()
    if record is None or record[1] <= int(time.time()):
        return None
    if not hmac.compare_digest(record[0], auth_version()):
        return None
    return AdminSession(token)


@auth.post("/admin")
def login():
    address = hashlib.sha256((request.remote_addr or "unknown").encode()).hexdigest()
    now = int(time.time())
    previous_token = current_user.get_id() if current_user.is_authenticated else None
    with connect() as db:
        brand = read_state(db)["content"]
        execute(db, "DELETE FROM login_attempts WHERE ts<?", (now - 900,))
        count = execute(db, "SELECT COUNT(*) FROM login_attempts WHERE address=?", (address,)).fetchone()[0]
        if count >= 10:
            return render_template("login.html", content=brand, error="Too many attempts. Try again in 15 minutes."), 429
        valid_password = check_password_hash(PASSWORD_HASH, request.form.get("password", "")[:1024])
        valid_username = hmac.compare_digest(request.form.get("username", "").encode(), ADMIN_USERNAME.encode())
        if not (valid_password and valid_username):
            execute(db, "INSERT INTO login_attempts(address,ts) VALUES(?,?)", (address, now))
            return render_template("login.html", content=brand, error="Invalid username or password."), 401
        execute(db, "DELETE FROM login_attempts WHERE address=?", (address,))
        execute(db, "DELETE FROM admin_sessions WHERE expires<=? OR auth_version<>?", (now, auth_version()))
        if previous_token:
            execute(db, "DELETE FROM admin_sessions WHERE token_hash=?", (token_hash(previous_token),))
        token = secrets.token_urlsafe(32)
        execute(db, "INSERT INTO admin_sessions(token_hash,auth_version,expires) VALUES(?,?,?)",
                (token_hash(token), auth_version(), now + ADMIN_SESSION_SECONDS))

    identity = visitor()
    session.clear()
    session["visitor"] = identity
    session.permanent = True
    login_user(AdminSession(token), remember=False)
    return redirect("/admin")


@auth.post("/logout")
@login_required
def logout():
    with connect() as db:
        execute(db, "DELETE FROM admin_sessions WHERE token_hash=?", (token_hash(current_user.get_id()),))
    identity = visitor()
    logout_user()
    session.clear()
    session["visitor"] = identity
    return "", 204
