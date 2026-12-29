import json
import sqlite3
from contextlib import contextmanager

from .config import DATA, DATABASE_URL, ROOT
from .content import normalize_content

@contextmanager
def connect():
    if DATABASE_URL:
        import psycopg
        connection = psycopg.connect(DATABASE_URL)
    else:
        connection = sqlite3.connect(DATA / "portfolio.db", timeout=15)
        connection.execute("PRAGMA journal_mode=WAL")
    try:
        with connection:
            yield connection
    finally:
        connection.close()

def execute(db, query, values=()):
    return db.execute(query.replace("?", "%s") if DATABASE_URL else query, values)

def initialize():
    with connect() as db:
        execute(db, "CREATE TABLE IF NOT EXISTS portfolio (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        execute(db, "CREATE TABLE IF NOT EXISTS likes (photo TEXT NOT NULL, visitor TEXT NOT NULL, PRIMARY KEY(photo, visitor))")
        execute(db, "CREATE TABLE IF NOT EXISTS login_attempts (address TEXT NOT NULL, ts BIGINT NOT NULL)")
        execute(db, "CREATE TABLE IF NOT EXISTS admin_sessions (token_hash TEXT PRIMARY KEY, auth_version TEXT NOT NULL, expires BIGINT NOT NULL)")
        execute(db, "INSERT INTO portfolio(id,payload) VALUES(1,?) ON CONFLICT(id) DO NOTHING",
                ((ROOT / "seed.json").read_text(),))


def read_state(db, lock=False):
    suffix = " FOR UPDATE" if lock and DATABASE_URL else ""
    if lock and not DATABASE_URL:
        execute(db, "BEGIN IMMEDIATE")
    row = execute(db, "SELECT payload FROM portfolio WHERE id=1" + suffix).fetchone()
    state = json.loads(row[0])
    state["content"] = normalize_content(state.get("content", {}))
    return state
