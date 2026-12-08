import sqlite3
from contextlib import closing

import config


def _run(query, params=()):
    with closing(sqlite3.connect(config.DB_PATH)) as db, db:
        return db.execute(query, params).fetchall()


def init():
    _run("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, lat REAL, lon REAL)")
    _run("CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY)")


def save_user(user_id, lat, lon):
    _run("INSERT OR REPLACE INTO users (id, lat, lon) VALUES (?, ?, ?)", (user_id, lat, lon))


def get_user(user_id):
    rows = _run("SELECT lat, lon FROM users WHERE id = ?", (user_id,))
    return rows[0] if rows else None


def all_users():
    return _run("SELECT id, lat, lon FROM users")


def is_seen(quake_id):
    return bool(_run("SELECT 1 FROM seen WHERE id = ?", (quake_id,)))


def mark_seen(quake_id):
    _run("INSERT OR IGNORE INTO seen VALUES (?)", (quake_id,))
