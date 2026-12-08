import json
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict

import config
from risk import Quake


def _run(query, params=()):
    with closing(sqlite3.connect(config.DB_PATH)) as db, db:
        return db.execute(query, params).fetchall()


def init():
    _run("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, lat REAL, lon REAL)")
    _run("CREATE TABLE IF NOT EXISTS shocks (id TEXT PRIMARY KEY, time REAL, data TEXT)")


def save_user(user_id, lat, lon):
    _run("INSERT OR REPLACE INTO users (id, lat, lon) VALUES (?, ?, ?)", (user_id, lat, lon))


def get_user(user_id):
    rows = _run("SELECT lat, lon FROM users WHERE id = ?", (user_id,))
    return rows[0] if rows else None


def all_users():
    return _run("SELECT id, lat, lon FROM users")


def is_seen(quake_id):
    return bool(_run("SELECT 1 FROM shocks WHERE id = ?", (quake_id,)))


def save_shock(quake_id, quake):
    _run("INSERT OR IGNORE INTO shocks VALUES (?, ?, ?)", (quake_id, quake.time, json.dumps(asdict(quake))))


def recent_shocks():
    since = time.time() - config.SERIES_HOURS * 3600
    rows = _run("SELECT data FROM shocks WHERE time >= ? ORDER BY time", (since,))
    return [Quake(**json.loads(data)) for data, in rows]
